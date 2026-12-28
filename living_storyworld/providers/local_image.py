"""Illustrations from a ComfyUI server, over its standard HTTP API.

The app draws with FLUX.2 klein 4B unless Settings has a workflow of the user's own.
"""

import copy
import io
import json
import re
import secrets
import time
from pathlib import Path
from typing import TYPE_CHECKING, Optional
from urllib.parse import quote

import requests
from PIL import Image

from ..exceptions import LivingStoryworldError, error_details
from .image import ImageGenerationResult, ImageProvider
from .local import validate_local_url

if TYPE_CHECKING:
    from ..settings import UserSettings  # Reads the catalog in this package

KLEIN = "FLUX.2 klein 4B"
# Where ComfyUI keeps each file of the model, how to recognize it, and the name to ask for.
KLEIN_FILES = {
    "diffusion_models": (r"flux[-_.]?2[-_.]klein[-_.]4b", "flux-2-klein-4b.safetensors"),
    "text_encoders": (r"qwen[-_.]?3[-_.]4b", "qwen_3_4b_fp4_flux2.safetensors"),
    "vae": (r"flux[-_.]?2[-_.]vae", "flux2-vae.safetensors"),
}
LARGEST_IMAGE = 50 << 20
SIZES = {"16:9": (1344, 768), "4:3": (1152, 864), "1:1": (1024, 1024), "3:4": (768, 1024), "9:16": (768, 1344)}


def find_klein(base_url: str) -> dict[str, str]:
    """The files of FLUX.2 klein 4B that this ComfyUI has, by folder."""
    found = {}
    for folder, (pattern, recommended) in KLEIN_FILES.items():
        response = requests.get(f"{base_url}/api/models/{folder}", timeout=8, allow_redirects=False)
        if response.status_code == 404:  # It does not have this folder
            continue
        response.raise_for_status()
        names = [name for name in response.json() if _is_klein(folder, pattern, name)]
        if names:
            found[folder] = next((name for name in names if name.endswith(recommended)), names[0])
    return found


def _is_klein(folder: str, pattern: str, name: str) -> bool:
    """Whether a file, or the folder it is in, has the name of a file the workflow needs."""
    parts = re.split(r"[\\/]", name)
    part = next((part for part in parts if re.search(pattern, part, re.I)), "")
    # The base version of the model needs many more steps than the workflow below takes.
    return bool(part) and not (folder == "diffusion_models" and "base" in f"{part}/{parts[-1]}".lower())


def missing_klein(found: dict[str, str]) -> list[str]:
    return [name for folder, (_, name) in KLEIN_FILES.items() if folder not in found]


def klein_workflow(files: dict[str, str], prompt: str, size: tuple[int, int], references: list[str]) -> dict:
    """Draw prompt, where "image 1" is the first of references (names of images uploaded to ComfyUI)."""

    def node(class_type, **inputs):
        return {"class_type": class_type, "inputs": inputs}

    width, height = size
    nodes = {
        "model": node("UNETLoader", unet_name=files["diffusion_models"], weight_dtype="default"),
        "encoder": node("CLIPLoader", clip_name=files["text_encoders"], type="flux2", device="default"),
        "vae": node("VAELoader", vae_name=files["vae"]),
        "prompt": node("CLIPTextEncode", text=prompt, clip=["encoder", 0]),
        "nothing": node("ConditioningZeroOut", conditioning=["prompt", 0]),
        "noise": node("RandomNoise", noise_seed=0),
        "sampler": node("KSamplerSelect", sampler_name="euler"),
        "steps": node("Flux2Scheduler", steps=4, width=width, height=height),
        "canvas": node("EmptyFlux2LatentImage", width=width, height=height, batch_size=1),
    }
    positive, negative = "prompt", "nothing"
    for number, name in enumerate(references, 1):
        nodes[f"image {number}"] = node("LoadImage", image=name)
        nodes[f"resized {number}"] = node(
            "ImageScaleToTotalPixels",
            image=[f"image {number}", 0],
            upscale_method="area",
            megapixels=0.6,
            resolution_steps=1,
        )
        nodes[f"latent {number}"] = node("VAEEncode", pixels=[f"resized {number}", 0], vae=["vae", 0])
        for kind, source in (("prompt", positive), ("nothing", negative)):
            nodes[f"{kind} {number}"] = node(
                "ReferenceLatent", conditioning=[source, 0], latent=[f"latent {number}", 0]
            )
        positive, negative = f"prompt {number}", f"nothing {number}"
    nodes["guide"] = node("CFGGuider", model=["model", 0], positive=[positive, 0], negative=[negative, 0], cfg=1.0)
    nodes["draw"] = node(
        "SamplerCustomAdvanced",
        noise=["noise", 0],
        guider=["guide", 0],
        sampler=["sampler", 0],
        sigmas=["steps", 0],
        latent_image=["canvas", 0],
    )
    nodes["decode"] = node("VAEDecode", samples=["draw", 0], vae=["vae", 0])
    nodes["save"] = node("SaveImage", filename_prefix="living-storyworld", images=["decode", 0])
    return nodes


def validate_workflow(value: str, prompt_node: str) -> dict:
    try:
        workflow = json.loads(value)
    except (ValueError, TypeError) as exc:
        raise ValueError("Import a ComfyUI workflow exported in API format.") from exc
    if (
        not isinstance(workflow, dict)
        or not workflow
        or any(
            not isinstance(node, dict)
            or not isinstance(node.get("inputs"), dict)
            or not isinstance(node.get("class_type"), str)
            for node in workflow.values()
        )
    ):
        raise ValueError("This is not an API workflow. Use Export (API) in ComfyUI.")
    if not isinstance(workflow.get(prompt_node, {}).get("inputs", {}).get("text"), str):
        raise ValueError("Choose the positive prompt node: it must have a text input.")
    return workflow


def download(response: requests.Response, longest: int = LARGEST_IMAGE) -> bytes:
    """The body of a streamed response, which stops coming once it is too large."""
    data = bytearray()
    for piece in response.iter_content(1 << 16):
        data += piece
        if len(data) > longest:
            raise LivingStoryworldError(f"The picture is larger than {LARGEST_IMAGE >> 20} MB")
    return bytes(data)


def save_image_bytes(data: bytes, output_path: Path) -> Path:
    """Decode before writing so failed responses cannot replace a valid image."""
    with Image.open(io.BytesIO(data)) as image:
        image.load()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        image.save(output_path, format="PNG")
    return output_path


class ComfyUIProvider(ImageProvider):
    def __init__(self, api_key=None, *, settings: Optional["UserSettings"] = None):
        from ..settings import load_user_settings

        settings = settings or load_user_settings()
        self.base_url = validate_local_url(settings.comfyui_base_url, default_path="")
        self.prompt_node = settings.comfyui_prompt_node
        self.workflow = (
            validate_workflow(settings.comfyui_workflow, self.prompt_node) if settings.comfyui_workflow else None
        )

    @property
    def takes_references(self):
        return self.workflow is None

    def generate(self, prompt, output_path, aspect_ratio="16:9", model=None, references=()):
        if model not in {None, "", "workflow"}:
            raise ValueError(
                "ComfyUI chooses the model in its workflow. Clear the picture model under Edit world first."
            )
        try:
            if self.workflow is None:
                size = SIZES.get(aspect_ratio, SIZES["16:9"])
                workflow = klein_workflow(self._klein(), prompt, size, [self._upload(path) for path in references])
            else:
                workflow = copy.deepcopy(self.workflow)
                workflow[self.prompt_node]["inputs"]["text"] = prompt
            for node in workflow.values():
                for name in ("seed", "noise_seed"):
                    if isinstance(node["inputs"].get(name), int):
                        node["inputs"][name] = secrets.randbelow(2**32)
            self._run(workflow, output_path)
        except requests.RequestException as exc:
            raise self.explain(exc) from exc
        return ImageGenerationResult(output_path, "comfyui", "workflow" if self.workflow else KLEIN, None)

    def _klein(self):
        found = find_klein(self.base_url)
        if missing := missing_klein(found):
            raise LivingStoryworldError(
                f"ComfyUI does not have {KLEIN} yet",
                help_text=f"Add {', '.join(missing)}, or import a workflow for another model in Settings",
            )
        return found

    def _upload(self, path):
        with path.open("rb") as image:
            response = requests.post(
                f"{self.base_url}/api/upload/image",
                files={"image": (f"living-storyworld-{path.name}", image, "image/png")},
                timeout=30,
                allow_redirects=False,
            )
        response.raise_for_status()
        return response.json()["name"]

    def explain(self, error):
        if isinstance(error, requests.ConnectionError):
            return LivingStoryworldError(
                f"ComfyUI is not answering at {self.base_url}",
                help_text="Start it, then try the picture again",
            )
        if isinstance(error, requests.Timeout):
            return LivingStoryworldError("ComfyUI took too long to answer")
        return LivingStoryworldError(
            f"ComfyUI reported an error: {error_details(error) or type(error).__name__}",
            help_text="Check its log for a missing model or node",
        )

    def _run(self, workflow, output_path):
        with requests.Session() as session:
            response = session.post(
                f"{self.base_url}/api/prompt",
                json={"prompt": workflow},
                timeout=15,
                allow_redirects=False,
            )
            response.raise_for_status()
            job_id = response.json().get("prompt_id")
            if not job_id:
                raise RuntimeError(
                    "ComfyUI rejected the workflow. Check its models and nodes in ComfyUI."
                )
            deadline = time.monotonic() + 300
            while time.monotonic() < deadline:
                response = session.get(
                    f"{self.base_url}/api/history/{quote(str(job_id), safe='')}",
                    timeout=15,
                    allow_redirects=False,
                )
                response.raise_for_status()
                result = response.json().get(job_id)
                if result:
                    if result.get("status", {}).get("status_str") == "error":
                        raise RuntimeError(
                            "ComfyUI could not run the workflow. Check its error log for a missing model or node."
                        )
                    images = [
                        image
                        for output in result.get("outputs", {}).values()
                        for image in output.get("images", [])
                    ]
                    if images:
                        # Prefer saved output over preview images from intermediate nodes.
                        image = next(
                            (item for item in images if item.get("type") == "output"),
                            images[0],
                        )
                        response = session.get(
                            f"{self.base_url}/api/view",
                            params=image,
                            timeout=30,
                            allow_redirects=False,
                            stream=True,
                        )
                        response.raise_for_status()
                        save_image_bytes(download(response), output_path)
                        return
                    if result.get("status", {}).get("completed"):
                        raise RuntimeError(
                            "The ComfyUI workflow finished without an image. Add a Save Image node."
                        )
                time.sleep(1)
            # Remove only our queued item; never interrupt somebody else's active job.
            session.post(
                f"{self.base_url}/api/queue",
                json={"delete": [job_id]},
                timeout=10,
                allow_redirects=False,
            )
        raise RuntimeError(
            "ComfyUI took more than five minutes. Check its queue before trying again."
        )

    def get_default_model(self):
        return "workflow"

    def estimate_cost(self, model=None):
        return None

    @property
    def provider_name(self):
        return "ComfyUI"

    @property
    def requires_api_key(self):
        return False

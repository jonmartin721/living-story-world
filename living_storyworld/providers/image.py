"""Image generation provider abstractions and implementations."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Callable, Optional, Sequence

from .catalog import default_model
from .text import _init_api_key

if TYPE_CHECKING:
    from ..settings import UserSettings  # Reads the catalog in this package


def _validate_image_data(image_data: bytes) -> bool:
    """Validate that image data is actually a valid image.

    Uses PIL to verify the image data can be opened and is a valid image format.
    Returns True if valid, False otherwise.
    """
    try:
        import io

        from PIL import Image

        # Try to open the image with PIL
        with Image.open(io.BytesIO(image_data)) as img:
            # Verify the image can be loaded
            img.verify()

        # If verify succeeds, try to actually load it to ensure it's fully valid
        with Image.open(io.BytesIO(image_data)) as img:
            # This will raise an exception if the image is corrupted
            img.load()

        return True
    except ImportError:
        # PIL not available, skip validation
        logging.warning("PIL not available, skipping image validation")
        return True
    except Exception as e:
        logging.warning(f"Invalid image data detected: {e}")
        return False


@dataclass
class ImageGenerationResult:
    """Result from image generation."""

    image_path: Path
    provider: str
    model: str
    estimated_cost: Optional[float]  # USD; None when pricing varies by route


class ImageProvider(ABC):
    """Abstract base class for image generation providers."""

    # Whether generate() can copy people from pictures of them
    takes_references = False

    @abstractmethod
    def generate(
        self,
        prompt: str,
        output_path: Path,
        aspect_ratio: str = "16:9",
        model: Optional[str] = None,
        references: Sequence[Path] = (),
    ) -> ImageGenerationResult:
        """Generate an image from a text prompt.

        Args:
            prompt: Text description of the image to generate
            output_path: Where to save the generated image
            aspect_ratio: Image aspect ratio (e.g., "16:9", "1:1", "4:3")
            model: Optional model override
            references: Pictures the prompt mentions as "image 1", "image 2" and so on.
                Only for providers with takes_references.

        Returns:
            ImageGenerationResult with path and metadata
        """
        pass

    @abstractmethod
    def get_default_model(self) -> str:
        """Get the default model for this provider."""
        pass

    @abstractmethod
    def estimate_cost(self, model: Optional[str] = None) -> float:
        """Estimate cost in USD for generating an image."""
        pass

    @property
    @abstractmethod
    def provider_name(self) -> str:
        """Human-readable provider name."""
        pass

    @property
    @abstractmethod
    def requires_api_key(self) -> bool:
        """Whether this provider requires an API key."""
        pass


class OpenAIImageProvider(ImageProvider):
    """Low-cost GPT Image illustrations using the existing OpenAI connection."""

    def __init__(self, api_key=None):
        self.api_key = _init_api_key("OPENAI_API_KEY", "OpenAI", api_key)

    def generate(self, prompt, output_path, aspect_ratio="16:9", model=None, references=()):
        import base64

        from openai import OpenAI

        model_name = model or self.get_default_model()
        if not model_name.startswith("gpt-image-"):
            raise ValueError("Choose a GPT Image model for OpenAI pictures in Settings or under Edit world.")
        size = "1024x1024" if aspect_ratio == "1:1" else "1024x1536" if aspect_ratio in {"3:4", "9:16"} else "1536x1024"
        with OpenAI(api_key=self.api_key, timeout=180, max_retries=0) as client:
            response = client.images.generate(model=model_name, prompt=prompt, size=size, quality="low", n=1)
        data = base64.b64decode(response.data[0].b64_json, validate=True)
        if not _validate_image_data(data):
            raise RuntimeError("OpenAI returned invalid image data.")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(data)
        cost = (.005 if size == "1024x1024" else .006) if model_name == "gpt-image-1-mini" else None
        return ImageGenerationResult(output_path, "openai", model_name, cost)

    def get_default_model(self):
        return default_model("openai", "image")

    def estimate_cost(self, model=None):
        return .006 if (model or self.get_default_model()) == "gpt-image-1-mini" else None

    @property
    def provider_name(self):
        return "OpenAI"

    @property
    def requires_api_key(self):
        return True


def get_image_provider(
    provider_name: str, api_key: Optional[str] = None, settings: Optional[UserSettings] = None
) -> ImageProvider:
    """Create a provider by its catalog key. Without an api_key it reads the environment.

    ComfyUI is described in settings, the saved ones if there are none.
    """
    from .horde import HordeImageProvider
    from .local_image import ComfyUIProvider

    providers: dict[str, Callable[..., ImageProvider]] = {
        "comfyui": partial(ComfyUIProvider, settings=settings),
        "horde": HordeImageProvider,
        "openai": OpenAIImageProvider,
    }
    provider_class = providers.get(provider_name.lower())
    if not provider_class:
        raise ValueError(
            f"Unknown image provider: {provider_name}. Available providers: {', '.join(providers)}"
        )
    return provider_class(api_key=api_key)

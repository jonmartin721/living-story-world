"""Find the model servers, ComfyUI and speech servers that are running on this computer."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Optional
from urllib.parse import urlparse

import requests

from ..settings import UserSettings
from .local import LocalProvider, LocalServer, OllamaProvider
from .speech import SpeechProvider, SpeechServer

logger = logging.getLogger(__name__)

OLLAMA_PORT = 11434
# LM Studio, llama.cpp (new and old), vLLM, KoboldCpp, Jan, TabbyAPI and GPT4All.
LOCAL_PORTS = (1234, 9931, 8080, 8000, 5001, 1337, 5000, 4891)
COMFYUI_PORTS = (8188, 8000)
KOKORO_PORT = 8880
# Windows takes two seconds to report that nothing listens on a port.
SCAN_TIMEOUT = (0.5, 3)
SERVERS = {"ollama": OllamaProvider, "local": LocalProvider}


def _address(url: str) -> tuple[str, Optional[int]]:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    return "127.0.0.1" if host == "localhost" else host, parsed.port


def _model_server(provider: str, url: str, api_key: Optional[str]) -> Optional[LocalServer]:
    try:
        server = SERVERS[provider](api_key, base_url=url)
        server.check_timeout = SCAN_TIMEOUT
        return server.read_server()
    except Exception as exc:
        logger.debug("No model server at %s: %s", url, exc)
        return None


def is_comfyui(url: str, timeout=SCAN_TIMEOUT) -> bool:
    try:
        response = requests.get(f"{url}/api/system_stats", timeout=timeout, allow_redirects=False)
        return response.ok and "system" in response.json()
    except (requests.RequestException, TypeError):
        return False


def _speech_server(url: str) -> Optional[SpeechServer]:
    try:
        return SpeechProvider(url, timeout=SCAN_TIMEOUT).read_server()
    except Exception as exc:
        logger.debug("No speech server at %s: %s", url, exc)
        return None


def find_servers(settings: UserSettings) -> tuple[list[LocalServer], list[str], list[SpeechServer]]:
    """Model servers, ComfyUI addresses and speech servers that answer, from Settings and the usual ports."""
    # Anything can listen on the usual ports, so only the saved addresses get the saved API key.
    candidates: dict[tuple, tuple[str, str, Optional[str]]] = {}
    for provider, url, api_key in [
        ("ollama", settings.ollama_base_url, None),
        ("ollama", f"http://127.0.0.1:{OLLAMA_PORT}/v1", "none"),
        ("local", settings.local_base_url, None),
        *(("local", f"http://127.0.0.1:{port}/v1", "none") for port in LOCAL_PORTS),
    ]:
        candidates.setdefault((provider, *_address(url)), (provider, url, api_key))
    comfyui: dict[tuple, str] = {}
    for url in [settings.comfyui_base_url, *(f"http://127.0.0.1:{port}" for port in COMFYUI_PORTS)]:
        comfyui.setdefault(_address(url), url)
    speech: dict[tuple, str] = {}
    for url in [settings.speech_base_url, f"http://127.0.0.1:{KOKORO_PORT}/v1"]:
        speech.setdefault(_address(url), url)

    with ThreadPoolExecutor(max_workers=len(candidates) + len(comfyui) + len(speech)) as pool:
        servers = [pool.submit(_model_server, *candidate) for candidate in candidates.values()]
        images = {url: pool.submit(is_comfyui, url) for url in comfyui.values()}
        voices = [pool.submit(_speech_server, url) for url in speech.values()]
        return (
            [found for found in (server.result() for server in servers) if found],
            [url for url, answers in images.items() if answers.result()],
            [found for found in (server.result() for server in voices) if found],
        )

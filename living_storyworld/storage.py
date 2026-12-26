from __future__ import annotations

import json
import logging
import os
import re
import sys
import tempfile
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Dict, Optional


def resolve_storage_root() -> Path:
    configured_root = os.environ.get("LIVING_STORYWORLD_ROOT")
    if configured_root:
        return Path(configured_root).expanduser().resolve()
    if getattr(sys, "frozen", False):
        return Path.cwd().resolve()
    return Path(__file__).resolve().parent.parent


ROOT = resolve_storage_root()
WORLDS_DIR = ROOT / "worlds"
CURRENT_FILE = ROOT / ".lsw_current"


def ensure_world_dirs(slug: str, *, create_new: bool = False) -> Dict[str, Path]:
    slug = validate_slug(slug)
    base = WORLDS_DIR / slug
    if create_new:
        base.mkdir(parents=True, exist_ok=False)
    (base / "chapters").mkdir(parents=True, exist_ok=True)
    (base / "media" / "scenes").mkdir(parents=True, exist_ok=True)
    (base / "media" / "characters").mkdir(parents=True, exist_ok=True)
    (base / "media" / "items").mkdir(parents=True, exist_ok=True)
    (base / "web").mkdir(parents=True, exist_ok=True)
    return {
        "base": base,
        "chapters": base / "chapters",
        "media": base / "media",
        "web": base / "web",
    }


def write_json(path: Path, data: Any) -> None:
    if is_dataclass(data) and not isinstance(data, type):
        data = asdict(data)  # type: ignore[arg-type]
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False))


def read_json(path: Path, default: Optional[Any] = None) -> Any:
    """Read JSON from file with fallback to default."""
    if not path.exists():
        return default

    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except json.JSONDecodeError as e:
        logging.error(f"Failed to parse JSON from {path}: {e}")
        return default
    except IOError as e:
        logging.error(f"Failed to read file {path}: {e}")
        return default


def read_text(path: Path) -> str:
    with path.open("r", encoding="utf-8") as f:
        return f.read()


def write_text(path: Path, text: str) -> None:
    """Replace one complete file, preserving its previous contents on failure."""
    _replace_file(path, text, mode="w", encoding="utf-8")


def write_bytes(path: Path, data: bytes) -> None:
    """Replace one complete file, preserving its previous contents on failure."""
    _replace_file(path, data, mode="wb")


def _replace_file(path: Path, content: Any, **options: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
            **options,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def slugify(value: str) -> str:
    """Convert string to safe filesystem slug."""
    value = value.strip().lower()
    value = re.sub(r"[^a-z0-9\-\s]", "", value)
    value = re.sub(r"\s+", "-", value)
    value = re.sub(r"-+", "-", value)
    value = value.strip("-") or "world"

    if ".." in value or "/" in value or "\\" in value:
        raise ValueError("Invalid slug: contains path traversal characters")
    if value.startswith("."):
        raise ValueError("Invalid slug: cannot start with dot")
    if len(value) > 100:
        raise ValueError("Invalid slug: too long (max 100 characters)")

    return value


def validate_slug(slug: str) -> str:
    """Validate slug for filesystem safety."""
    if not slug:
        raise ValueError("Slug cannot be empty")

    # Prevent path traversal - yeah it's paranoid but better safe than sorry
    if ".." in slug or "/" in slug or "\\" in slug:
        raise ValueError("Invalid slug: contains path traversal characters")
    if slug.startswith(".") or slug.startswith("-"):
        raise ValueError("Invalid slug: cannot start with dot or dash")
    if not re.match(r"^[a-z0-9][a-z0-9\-]*[a-z0-9]$|^[a-z0-9]$", slug):
        raise ValueError(
            "Invalid slug: must contain only lowercase letters, numbers, and hyphens"
        )
    if len(slug) > 100:
        raise ValueError("Invalid slug: too long (max 100 characters)")

    return slug


def set_current_world(slug: str) -> None:
    write_text(CURRENT_FILE, slug)


def get_current_world() -> Optional[str]:
    if CURRENT_FILE.exists():
        return read_text(CURRENT_FILE).strip() or None
    return None

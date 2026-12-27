from __future__ import annotations

import errno
import json
import logging
import os
import re
import shutil
import stat
import sys
import tempfile
import time
from contextlib import suppress
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional, TypeVar

from .exceptions import LivingStoryworldError

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

T = TypeVar("T")


def resolve_storage_root() -> Path:
    configured_root = os.environ.get("LIVING_STORYWORLD_ROOT")
    if configured_root:
        return Path(configured_root).expanduser().resolve()
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parent.parent
    # Next to the downloaded app. Up to 3.1 it was the folder the app was started from.
    app, home = Path(sys.executable).resolve().parent, Path.home() / "Living Storyworld"
    for folder in (app, Path.cwd().resolve(), home):
        if any(folder.glob("worlds/*/world.json")):
            return folder
    return app if _can_write(app) else home


def _can_write(folder: Path) -> bool:
    """Try it, since os.access says yes to protected folders on Windows."""
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


ROOT = resolve_storage_root()
WORLDS_DIR = ROOT / "worlds"
CURRENT_FILE = ROOT / ".lsw_current"
# Folders that are not worlds, or not any more
DELETED = ".deleted-"
COPYING = ".copying-"


def world_dirs(slug: str, *, create_new: bool = False) -> Dict[str, Path]:
    slug = validate_slug(slug)
    base = WORLDS_DIR / slug
    if create_new:
        try:
            base.mkdir(parents=True)
        except FileExistsError:
            # Up to 2.2, a world that was read while it was deleted left its empty folders behind.
            if any(path.is_file() for path in base.rglob("*")):
                raise
        (base / "chapters").mkdir(exist_ok=True)
        (base / "media" / "scenes").mkdir(parents=True, exist_ok=True)
    return {
        "base": base,
        "chapters": base / "chapters",
        "media": base / "media",
    }


def world_folders() -> list[Path]:
    return [folder for folder in WORLDS_DIR.glob("*/") if not folder.name.startswith(".")]


class WorldBusyError(LivingStoryworldError):
    def __init__(self) -> None:
        super().__init__(
            "Another program is changing this world",
            help_text="Wait until the other window or the command line is done, then try again",
        )


class WorldLock:
    """Lets one program at a time change a world. The system frees it if that program crashes."""

    def __init__(self, slug: str) -> None:
        # Outside the world's folder, which Windows could not delete with an open file in it
        self._path = WORLDS_DIR / ".locks" / validate_slug(slug)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self._path, "ab")
        try:
            if sys.platform == "win32":
                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                fcntl.flock(self._file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                self._file.close()
                raise WorldBusyError() from exc
            logging.warning("%s can't be locked: %s", self._path, exc)  # Some network drives

    def release(self) -> None:
        # The file stays. Another program may have opened it to lock it next.
        self._file.close()

    def __enter__(self) -> WorldLock:
        return self

    def __exit__(self, *_: object) -> None:
        self.release()


def when_free(action: Callable[[], T]) -> T:
    """Do something with a file or folder. Windows refuses while it is open elsewhere, which is soon over."""
    for wait in (0.01, 0.02, 0.05, 0.1, 0.2, 0.4):
        try:
            return action()
        except PermissionError:
            time.sleep(wait)
    return action()


def delete_file(path: Path) -> None:
    """Delete a file that nothing needs any more. One that is still open may stay."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logging.debug("%s is in use, so it stays", path)


def delete_folder(folder: Path) -> None:
    """Delete a folder that nothing needs any more. What is still open stays until the app starts again."""
    if sys.platform == "win32":
        for path in folder.rglob("*"):
            with suppress(OSError):
                path.chmod(stat.S_IWRITE)  # Windows does not delete read-only files.
    shutil.rmtree(folder, ignore_errors=True)


def delete_leftovers() -> None:
    for folder in WORLDS_DIR.glob(f"{DELETED}*/"):
        delete_folder(folder)
    for folder in WORLDS_DIR.glob(f"{COPYING}*/"):
        # Another copy of the app may still be filling it.
        with suppress(WorldBusyError, ValueError), WorldLock(folder.name.removeprefix(COPYING)):
            delete_folder(folder)


def write_json(path: Path, data: Any) -> None:
    if is_dataclass(data) and not isinstance(data, type):
        data = asdict(data)  # type: ignore[arg-type]
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False))


def read_json(path: Path, default: Optional[Any] = None) -> Any:
    """Read JSON from file with fallback to default."""
    if not path.exists():
        return default

    try:
        return json.loads(read_text(path))
    except ValueError as e:
        logging.error(f"Failed to parse JSON from {path}: {e}")
        return default
    except IOError as e:
        logging.error(f"Failed to read file {path}: {e}")
        return default


def read_text(path: Path) -> str:
    return when_free(lambda: path.read_text(encoding="utf-8"))


def write_text(path: Path, text: str) -> None:
    """Replace one complete file, preserving its previous contents on failure."""
    _replace_file(path, text, mode="w", encoding="utf-8")


def write_bytes(path: Path, data: bytes) -> None:
    """Replace one complete file, preserving its previous contents on failure."""
    _replace_file(path, data, mode="wb")


def _replace_file(path: Path, content: Any, **options: Any) -> None:
    """The folder has to be there: making it here would bring back a world that was just deleted."""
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
        written = temporary
        when_free(lambda: os.replace(written, path))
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


def free_slug(title: str) -> str:
    """A folder name for a new world. Titles can be long, alike or in a script that slugify drops."""
    base = slugify(title[:80])
    number, slug = 2, base
    while (WORLDS_DIR / slug).exists():
        slug, number = f"{base}-{number}", number + 1
    return slug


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


def forget_current_world(slug: str) -> None:
    if get_current_world() == slug:
        CURRENT_FILE.unlink(missing_ok=True)


def get_current_world() -> Optional[str]:
    if CURRENT_FILE.exists():
        return read_text(CURRENT_FILE).strip() or None
    return None

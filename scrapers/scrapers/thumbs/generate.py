import logging
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

logger = logging.getLogger("scrapers.thumbs")

TINY_SIZE = (22, 30)
MEDIUM_SIZE = (100, 100)
VALID_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


def _resize_if_missing(src: Path, dest: Path, size: tuple[int, int]) -> bool:
    if dest.exists():
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as img:
        converted = img.convert("RGB") if dest.suffix.lower() in {".jpg", ".jpeg"} else img
        fitted = ImageOps.fit(converted, size, Image.Resampling.LANCZOS)
        fitted.save(dest)
    return True


def generate_thumbnails(images_dir: Path, dry_run: bool = False) -> dict[str, Any]:
    """Generate missing people_tiny (22x30) and people_medium (100x100) thumbnails from people/."""
    src_dir = images_dir / "people"
    tiny_dir = images_dir / "people_tiny"
    medium_dir = images_dir / "people_medium"

    if not src_dir.is_dir():
        return {"scanned": 0, "tiny_created": 0, "medium_created": 0, "errors": 0}

    scanned = tiny_created = medium_created = errors = 0
    for src in sorted(src_dir.iterdir()):
        if not src.is_file() or src.suffix.lower() not in VALID_EXTENSIONS:
            continue
        scanned += 1
        try:
            if dry_run:
                if not (tiny_dir / src.name).exists():
                    tiny_created += 1
                if not (medium_dir / src.name).exists():
                    medium_created += 1
            else:
                if _resize_if_missing(src, tiny_dir / src.name, TINY_SIZE):
                    tiny_created += 1
                if _resize_if_missing(src, medium_dir / src.name, MEDIUM_SIZE):
                    medium_created += 1
        except Exception as exc:
            errors += 1
            logger.warning("Failed resizing %s: %s", src.name, exc)

    return {
        "scanned": scanned,
        "tiny_created": tiny_created,
        "medium_created": medium_created,
        "errors": errors,
    }

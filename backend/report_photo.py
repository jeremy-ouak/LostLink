"""Normalize a small photo in memory. Do not keep client names, EXIF or public files."""
from base64 import b64encode
from io import BytesIO

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_FILE = 3 * 1024 * 1024
MAX_JPEG = 768 * 1024
MIMES = {"JPEG": "image/jpeg", "PNG": "image/png"}


def normalize_photo(raw: bytes, mime: str) -> str:
    if not raw or len(raw) > MAX_FILE or mime not in MIMES.values():
        raise ValueError("invalid_photo")
    try:
        with Image.open(BytesIO(raw), formats=list(MIMES)) as probe:
            if (MIMES[probe.format] != mime or probe.width * probe.height > 16_000_000
                    or getattr(probe, "is_animated", False)):
                raise ValueError("invalid_photo")
            probe.verify()
        with Image.open(BytesIO(raw), formats=list(MIMES)) as im:
            im.thumbnail((1280, 1280))
            oriented = ImageOps.exif_transpose(im).convert("RGBA")
            result = Image.new("RGB", oriented.size, "white")
            result.paste(oriented, mask=oriented.getchannel("A"))
            for quality in (84, 70, 55):
                out = BytesIO()
                result.save(out, "JPEG", quality=quality)
                if out.tell() <= MAX_JPEG:
                    return b64encode(out.getvalue()).decode("ascii")
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError, Image.DecompressionBombError,
            OverflowError, TypeError, IndexError, KeyError) as exc:
        raise ValueError("invalid_photo") from exc
    raise ValueError("invalid_photo")

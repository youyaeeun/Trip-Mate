from io import BytesIO
from struct import error as StructError

from PIL import Image, ImageOps


MAX_MEMORY_PHOTO_BYTES = 1_500_000
MAX_SOURCE_EDGE = 4096
MAX_SOURCE_PIXELS = 12_000_000
MAX_SAVED_EDGE = 1440


class InvalidMemoryImage(ValueError):
    pass


def normalize_memory_image(photo: bytes) -> bytes:
    """Decode JPEG pixels, apply EXIF orientation, and write a JPEG without metadata."""
    if len(photo) > MAX_MEMORY_PHOTO_BYTES:
        raise InvalidMemoryImage("사진 용량이 너무 커요.")
    try:
        with Image.open(BytesIO(photo), formats=("JPEG",)) as original:
            width, height = original.size
            if max(width, height) > MAX_SOURCE_EDGE or width * height > MAX_SOURCE_PIXELS:
                raise InvalidMemoryImage("사진 해상도가 너무 높아요.")
            with ImageOps.exif_transpose(original) as oriented:
                oriented.thumbnail((MAX_SAVED_EDGE, MAX_SAVED_EDGE))
                with oriented.convert("RGB") as clean:
                    clean.info.clear()
                    for quality in (88, 74):
                        output = BytesIO()
                        clean.save(output, format="JPEG", quality=quality)
                        if output.tell() <= MAX_MEMORY_PHOTO_BYTES:
                            return output.getvalue()
    except InvalidMemoryImage:
        raise
    except (OSError, ValueError, SyntaxError, StructError, Image.DecompressionBombError) as failure:
        raise InvalidMemoryImage("사진을 읽을 수 없어요.") from failure
    raise InvalidMemoryImage("사진 용량이 너무 커요.")

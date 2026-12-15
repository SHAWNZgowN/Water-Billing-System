import os
from datetime import date
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone
from PIL import Image, UnidentifiedImageError
from PIL.Image import DecompressionBombError

PHT_TZ = ZoneInfo("Asia/Manila")

SUPPORTED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png"}
SUPPORTED_IMAGE_FORMATS = {"JPEG", "PNG"}
DEFAULT_MAX_IMAGE_SIZE = 5 * 1024 * 1024  # 5 MB


def today_pht() -> date:
    """Return the current calendar date in Philippine Standard Time (Asia/Manila)."""
    return timezone.localdate(timezone=PHT_TZ)


def validate_meter_reading_image(file):
    """Validate uploaded meter reading evidence image.

    Enforces:
    - Maximum file size (default 5 MB) before parsing / persistence.
    - Non-empty content.
    - Supported extensions (.jpg, .jpeg, .png).
    - Valid image header and content integrity verified via Pillow.
    - Decoded image format matches accepted formats (JPEG, PNG).
    - File extension matches decoded content.
    - Decompression bomb safety.
    """
    if not file:
        return

    # 1. Size check before decompression or parsing
    max_size = getattr(settings, "METER_READING_IMAGE_MAX_SIZE", DEFAULT_MAX_IMAGE_SIZE)
    if hasattr(file, "size") and file.size is not None:
        if file.size == 0:
            raise ValidationError(
                "Upload a valid image. The file you uploaded was either not an image or corrupted."
            )
        if file.size > max_size:
            max_mb = max_size // (1024 * 1024) or 5
            raise ValidationError(f"Image size exceeds the maximum allowed limit of {max_mb} MB.")

    # 2. Extension check
    filename = getattr(file, "name", "") or ""
    ext = os.path.splitext(filename)[1].lower()
    if ext not in SUPPORTED_IMAGE_EXTENSIONS:
        raise ValidationError(
            f"Unsupported file extension '{ext}'. Only JPEG (.jpg, .jpeg) and PNG (.png) files "
            "are supported."
        )

    # 3. Pillow integrity and format validation
    pos = file.tell() if hasattr(file, "tell") else 0
    file.seek(0)

    try:
        with Image.open(file) as img:
            img.verify()
            detected_format = img.format
    except (UnidentifiedImageError, OSError, SyntaxError):
        raise ValidationError(
            "Upload a valid image. The file you uploaded was either not an image or corrupted."
        )
    except DecompressionBombError:
        raise ValidationError("Image file is too large or exceeds decompression limits.")
    except Exception:
        raise ValidationError(
            "Upload a valid image. The file you uploaded was either not an image or corrupted."
        )
    finally:
        file.seek(pos)

    # 4. Format allow-list
    if detected_format not in SUPPORTED_IMAGE_FORMATS:
        raise ValidationError(
            f"Unsupported image format '{detected_format}'. Only JPEG and PNG formats are allowed."
        )

    # 5. Extension and content match
    if detected_format == "JPEG" and ext not in {".jpg", ".jpeg"}:
        raise ValidationError(f"Image content (JPEG) does not match file extension ({ext}).")
    if detected_format == "PNG" and ext != ".png":
        raise ValidationError(f"Image content (PNG) does not match file extension ({ext}).")

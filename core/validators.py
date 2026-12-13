from django.core.exceptions import ValidationError

MAX_IMAGE_BYTES = 2 * 1024 * 1024  # 2 MB


def validate_image_size(file):
    if file.size > MAX_IMAGE_BYTES:
        raise ValidationError("Image file too large (maximum size is 2 MB).")

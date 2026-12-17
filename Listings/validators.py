import os
import re
from django.core.exceptions import ValidationError

ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "heic"}
ALLOWED_DOCUMENT_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "docx", "doc"}

MAX_IMAGE_SIZE_MB = 10
MAX_IMAGE_SIZE_BYTES = MAX_IMAGE_SIZE_MB * 1024 * 1024

MAX_DOCUMENT_SIZE_MB = 10
MAX_DOCUMENT_SIZE_BYTES = MAX_DOCUMENT_SIZE_MB * 1024 * 1024

MAX_IMAGES_PER_REQUEST = 30
MAX_DOCUMENTS_PER_REQUEST = 15


def sanitize_filename(filename: str) -> str:
    """
    Sanitize filename by stripping directory traversal sequences and unsafe characters.
    """
    if not filename:
        return ""
    # Extract only the base filename without path
    base = os.path.basename(str(filename)).strip()
    # Strip null bytes and dangerous control characters
    base = re.sub(r'[\x00-\x1f\x7f<>:"/\\|?*]', '_', base)
    # Prevent leading dots/hidden files or dotdot
    base = re.sub(r'^\.+', '', base)
    return base or "unnamed_file"


def validate_image_file(file_obj):
    """
    Validates that a file object has an allowed image extension and does not exceed MAX_IMAGE_SIZE_MB.
    Suitable for use as a Django model field validator or standalone view validator.
    """
    if not file_obj:
        return
    filename = getattr(file_obj, "name", "")
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if not ext or ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValidationError(
            f"Unsupported image extension '.{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_IMAGE_EXTENSIONS))}."
        )
    size = getattr(file_obj, "size", None)
    if size and size > MAX_IMAGE_SIZE_BYTES:
        mb = size / (1024 * 1024)
        raise ValidationError(
            f"Image '{filename}' ({mb:.2f} MB) exceeds maximum allowed size of {MAX_IMAGE_SIZE_MB} MB."
        )


def validate_document_file(file_obj):
    """
    Validates that a file object has an allowed document extension and does not exceed MAX_DOCUMENT_SIZE_MB.
    Suitable for use as a Django model field validator or standalone view validator.
    """
    if not file_obj:
        return
    filename = getattr(file_obj, "name", "")
    ext = os.path.splitext(filename)[1].lower().lstrip(".")
    if not ext or ext not in ALLOWED_DOCUMENT_EXTENSIONS:
        raise ValidationError(
            f"Unsupported document extension '.{ext}'. Allowed formats: {', '.join(sorted(ALLOWED_DOCUMENT_EXTENSIONS))}."
        )
    size = getattr(file_obj, "size", None)
    if size and size > MAX_DOCUMENT_SIZE_BYTES:
        mb = size / (1024 * 1024)
        raise ValidationError(
            f"Document '{filename}' ({mb:.2f} MB) exceeds maximum allowed size of {MAX_DOCUMENT_SIZE_MB} MB."
        )


def validate_uploaded_files(files, file_type="image", max_count=None):
    """
    Helper function to validate a collection of uploaded files.
    file_type: 'image' or 'document'
    Raises django.core.exceptions.ValidationError with all aggregated errors if any fail.
    """
    if not files:
        return

    limit = max_count or (MAX_IMAGES_PER_REQUEST if file_type == "image" else MAX_DOCUMENTS_PER_REQUEST)
    if len(files) > limit:
        raise ValidationError(
            f"Too many {file_type} files uploaded ({len(files)}). Maximum allowed is {limit}."
        )

    validator = validate_image_file if file_type == "image" else validate_document_file
    errors = []
    for f in files:
        try:
            validator(f)
        except ValidationError as err:
            errors.extend(err.messages)

    if errors:
        raise ValidationError(errors)

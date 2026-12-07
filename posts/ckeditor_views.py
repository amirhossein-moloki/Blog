import os

from django.contrib.auth.decorators import login_required
from django.core.files.storage import default_storage
from django.http import HttpResponseForbidden, JsonResponse
from django.views.decorators.http import require_POST
from PIL import Image, UnidentifiedImageError

from common.utils.files import get_sanitized_filename
from medias.models import Media

ALLOWED_CKEDITOR_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_CKEDITOR_IMAGE_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}
FORMAT_TO_EXTENSION = {"JPEG": ".jpg", "PNG": ".png", "GIF": ".gif", "WEBP": ".webp"}
MAX_CKEDITOR_IMAGE_BYTES = 10 * 1024 * 1024
MAX_CKEDITOR_IMAGE_PIXELS = 40_000_000


@login_required
@require_POST
def ckeditor_upload_view(request):
    """
    EN:
    Custom upload view for CKEditor 5.
    Handles image uploads with strict extension & PIL image verification and creates a Media object.

    FA:
    نمای آپلود سفارشی برای CKEditor 5 با بررسی سخت‌گیرانه پسوند و محتوای تصویر.
    """
    is_author = hasattr(request.user, "authorprofile")
    if not (request.user.is_staff or is_author):
        return HttpResponseForbidden("You do not have permission to upload files.")

    uploaded_file = request.FILES.get("upload")
    if not uploaded_file:
        return JsonResponse({"error": "Invalid request."}, status=400)

    if getattr(uploaded_file, "size", 0) > MAX_CKEDITOR_IMAGE_BYTES:
        return JsonResponse(
            {"error": "Image file exceeds 10 MB limit."}, status=413
        )

    ext = os.path.splitext(uploaded_file.name or "")[1].lower()
    if ext not in ALLOWED_CKEDITOR_IMAGE_EXTENSIONS:
        return JsonResponse(
            {"error": "Unsupported image file extension."}, status=400
        )

    content_type = (getattr(uploaded_file, "content_type", "") or "").lower()
    if (
        not content_type.startswith("image/")
        or "svg" in content_type
        or "xml" in content_type
    ):
        return JsonResponse(
            {"error": "The uploaded file is not a supported raster image."},
            status=400,
        )

    try:
        uploaded_file.seek(0)
        with Image.open(uploaded_file) as img:
            width, height = img.size
            if width * height > MAX_CKEDITOR_IMAGE_PIXELS:
                return JsonResponse(
                    {"error": "Image resolution exceeds safe limits."}, status=400
                )
            img.verify()
            img_format = (img.format or "").upper()
        if img_format not in ALLOWED_CKEDITOR_IMAGE_FORMATS:
            return JsonResponse(
                {"error": "Unsupported or potentially unsafe image format."},
                status=400,
            )
        safe_stem = (
            os.path.splitext(os.path.basename(uploaded_file.name or "image"))[0]
            or "image"
        )
        uploaded_file.name = f"{safe_stem}{FORMAT_TO_EXTENSION[img_format]}"
    except (UnidentifiedImageError, OSError, ValueError):
        return JsonResponse(
            {"error": "The uploaded file is not a valid image."}, status=400
        )
    finally:
        uploaded_file.seek(0)

    sanitized_name = get_sanitized_filename(uploaded_file.name)
    storage_key = default_storage.save(sanitized_name, uploaded_file)
    file_url = default_storage.url(storage_key)

    Media.objects.create(
        storage_key=storage_key,
        url=file_url,
        mime=uploaded_file.content_type,
        size_bytes=uploaded_file.size,
        title=sanitized_name,
        uploaded_by=request.user,
        type="image",
    )

    return JsonResponse({"url": file_url})

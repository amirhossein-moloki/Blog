from django.conf import settings
from django.core.exceptions import ValidationError
from django.http import Http404, JsonResponse
from django.utils.translation import gettext_lazy as _
from django_ckeditor_5.forms import UploadFileForm
from django_ckeditor_5.views import handle_uploaded_file
from PIL import Image, UnidentifiedImageError

MAX_CKEDITOR_IMAGE_BYTES = 10 * 1024 * 1024
MAX_CKEDITOR_IMAGE_PIXELS = 40_000_000
ALLOWED_CKEDITOR_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_CKEDITOR_FORMATS = {"JPEG", "PNG", "GIF", "WEBP"}
FORMAT_TO_EXTENSION = {"JPEG": ".jpg", "PNG": ".png", "GIF": ".gif", "WEBP": ".webp"}


def _error_response(message, status=400):
    """
    EN: Helper function to return a standardized JSON error response.
    FA: تابع کمکی برای بازگرداندن یک پاسخ خطای JSON استاندارد.
    """
    return JsonResponse({"error": {"message": message}}, status=status)


def ckeditor5_upload(request):
    """
    EN:
    Custom upload view for CKEditor 5 that adds extra permission checks and error handling.
    Restricts uploads to staff members.

    FA:
    نمای آپلود سفارشی برای CKEditor 5 که بررسی‌های دسترسی و مدیریت خطای اضافی را اضافه می‌کند.
    آپلود را به اعضای کارکنان (staff) محدود می‌کند.
    """
    if request.method != "POST":
        raise Http404(_("Page not found."))

    if not request.user.is_staff:
        return _error_response(
            _(
                "You do not have permission to upload. Please log in with an account that has appropriate access."
            ),
            status=403,
        )

    form = UploadFileForm(request.POST, request.FILES)
    import os

    try:
        upload_file = request.FILES["upload"]
    except KeyError:
        return _error_response(_("No file has been sent for upload."))

    if getattr(upload_file, "size", 0) > MAX_CKEDITOR_IMAGE_BYTES:
        return _error_response(_("Image file exceeds 10 MB limit."), status=413)

    ext = os.path.splitext(upload_file.name or "")[1].lower()
    content_type = (getattr(upload_file, "content_type", "") or "").lower()
    if (
        ext not in ALLOWED_CKEDITOR_EXTENSIONS
        or not content_type.startswith("image/")
        or "svg" in content_type
        or "xml" in content_type
    ):
        return _error_response(
            _("Only PNG, JPEG, GIF, and WEBP images are allowed (SVG/HTML blocked).")
        )

    try:
        upload_file.seek(0)
        with Image.open(upload_file) as img:
            width, height = img.size
            if width * height > MAX_CKEDITOR_IMAGE_PIXELS:
                return _error_response(_("Image resolution exceeds safe limits."))
            img.verify()
            img_format = (img.format or "").upper()
        if img_format not in ALLOWED_CKEDITOR_FORMATS:
            return _error_response(_("Unsupported or potentially unsafe image format."))
        safe_base = os.path.splitext(os.path.basename(upload_file.name or "image"))[0] or "image"
        upload_file.name = f"{safe_base}{FORMAT_TO_EXTENSION[img_format]}"
    except (UnidentifiedImageError, OSError, ValueError):
        return _error_response(
            _(
                "The selected file is not a valid image. Please upload one of the supported formats."
            ),
        )
    finally:
        upload_file.seek(0)

    if form.is_valid():
        try:
            url = handle_uploaded_file(upload_file)
        except ValidationError as exc:
            return _error_response(" ".join(exc.messages))
        except Exception:
            return _error_response(
                _("File upload failed. Please try again."), status=500
            )

        return JsonResponse({"url": url})

    error_messages = []
    for field_errors in form.errors.get_json_data().values():
        for err in field_errors:
            message = err.get("message")
            if message:
                error_messages.append(message)

    detail = " ".join(error_messages).strip()
    if not detail:
        detail = _("The submitted file is not valid. Please check its format and size.")

    return _error_response(detail)

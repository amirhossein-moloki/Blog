import os
import uuid
from urllib.parse import quote

from django.utils.text import slugify

MAX_FILENAME_LENGTH = 120
# FileSystemStorage.url percent-encodes non-ASCII names (each Persian/Cyrillic
# character becomes ~3 characters), so cap the encoded form as well to keep the
# resulting media URL safely under the Media.url column limit (500 chars).
MAX_ENCODED_FILENAME_LENGTH = 300


def get_sanitized_filename(filename):
    """
    EN:
    Generates a sanitized filename by slugifying the base name and preserving the extension.
    The result is capped at MAX_FILENAME_LENGTH characters (extension included) and its
    percent-encoded form at MAX_ENCODED_FILENAME_LENGTH, so the stored storage_key and the
    derived media URL stay within filesystem name-length and database column limits;
    longer names used to fail media uploads with a 500 error.

    FA:
    تولید یک نام فایل پاکسازی شده با تبدیل نام اصلی به اسلاگ و حفظ پسوند.
    طول نتیجه (همراه پسوند) به MAX_FILENAME_LENGTH کاراکتر و شکل percent-encoded آن به
    MAX_ENCODED_FILENAME_LENGTH محدود می‌شود تا storage_key و URL رسانه از محدودیت
    طول نام فایل در فایل‌سیستم و ستون دیتابیس عبور نکند؛ نام‌های طولانی قبلاً
    باعث خطای ۵۰۰ در آپلود رسانه می‌شدند.
    """
    base, ext = os.path.splitext(filename)
    ext = ext.lower()
    sanitized_base = (
        slugify(base)
        or slugify(base, allow_unicode=True)
        or uuid.uuid4().hex[:8]
    )
    max_base_length = max(1, MAX_FILENAME_LENGTH - len(ext))
    if len(sanitized_base) > max_base_length:
        sanitized_base = sanitized_base[:max_base_length].rstrip("-_.")
    max_encoded_base_length = max(1, MAX_ENCODED_FILENAME_LENGTH - len(quote(ext)))
    while sanitized_base and len(quote(sanitized_base)) > max_encoded_base_length:
        sanitized_base = sanitized_base[:-1]
    sanitized_base = sanitized_base.rstrip("-_.")
    if not sanitized_base:
        sanitized_base = uuid.uuid4().hex[:8]
    return f"{sanitized_base}{ext}"


def get_sanitized_upload_path(instance, filename):
    """
    EN:
    Generates a unique upload path using a UUID and a sanitized filename.
    Useful for preventing filename collisions and securing file access.

    FA:
    تولید یک مسیر آپلود منحصر به فرد با استفاده از UUID و نام فایل پاکسازی شده.
    مفید برای جلوگیری از تداخل نام فایل‌ها و امنیت دسترسی به فایل.
    """
    ext = filename.split(".")[-1]
    filename = f"{uuid.uuid4()}.{ext}"
    return os.path.join("uploads", filename)

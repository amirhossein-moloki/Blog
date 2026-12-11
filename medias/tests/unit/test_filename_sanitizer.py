from urllib.parse import quote

from django.test import SimpleTestCase

from common.utils.files import (
    MAX_ENCODED_FILENAME_LENGTH,
    MAX_FILENAME_LENGTH,
    get_sanitized_filename,
)


class SanitizedFilenameTests(SimpleTestCase):
    def test_short_ascii_name_unchanged(self):
        self.assertEqual(get_sanitized_filename("photo.jpg"), "photo.jpg")

    def test_extension_lowercased(self):
        self.assertEqual(get_sanitized_filename("Photo.PNG"), "photo.png")

    def test_long_ascii_name_capped(self):
        key = get_sanitized_filename(("a" * 400) + ".png")
        self.assertLessEqual(len(key), MAX_FILENAME_LENGTH)
        self.assertTrue(key.endswith(".png"))

    def test_long_persian_name_fits_encoded_budget(self):
        name = ("گیم-نت-چیست-راهنمای-اولین-تجربه-برای-تازه‌واردها-" * 8) + ".webp"
        key = get_sanitized_filename(name)
        self.assertLessEqual(len(key), MAX_FILENAME_LENGTH)
        self.assertLessEqual(len(quote(key)), MAX_ENCODED_FILENAME_LENGTH)
        self.assertTrue(key.endswith(".webp"))
        self.assertLess(len("/media/" + quote(key)), 500)

    def test_name_without_slugifiable_base_gets_fallback(self):
        key = get_sanitized_filename("---...---.jpg")
        self.assertTrue(key.endswith(".jpg"))
        self.assertGreater(len(key), len(".jpg"))

import hmac
from django.conf import settings
from django.contrib.auth import get_user_model
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework import authentication, exceptions

User = get_user_model()


class StaticAPIKeyAuthentication(authentication.BaseAuthentication):
    """
    EN:
    Custom authentication class that uses a static API Key.
    The key is expected in the 'X-API-Key' header.
    If valid, it authenticates the user specified in 'X-Test-User' header,
    or the first superuser found in the system if no user is specified.

    FA:
    کلاس احراز هویت سفارشی که از یک کلید API ثابت استفاده می‌کند.
    کلید در هدر 'X-API-Key' انتظار می‌رود.
    در صورت معتبر بودن، کاربر مشخص شده در هدر 'X-Test-User' را احراز هویت می‌کند،
    یا اگر کاربری مشخص نشده باشد، اولین ابرکاربر (superuser) موجود در سیستم را احراز هویت می‌کند.
    """

    def authenticate(self, request):
        is_allowed_env = (
            getattr(settings, "DEBUG", False)
            or getattr(settings, "IS_TESTING", False)
            or getattr(settings, "ENABLE_STATIC_API_KEY_AUTH", False)
        )
        if not is_allowed_env:
            return None

        api_key = request.META.get("HTTP_X_API_KEY")
        if not api_key:
            return None

        static_key = getattr(settings, "STATIC_API_KEY", None)
        if not static_key:
            return None

        if not hmac.compare_digest(str(api_key), str(static_key)):
            raise exceptions.AuthenticationFailed("Invalid API Key")

        anon_usernames = {"AnonymousUser"}
        configured_anon = getattr(settings, "ANONYMOUS_USER_NAME", None)
        if configured_anon:
            anon_usernames.add(configured_anon)
        active_users = User.objects.filter(is_active=True).exclude(
            username__in=anon_usernames
        )

        # EN: Header to specify which user to authenticate as
        # FA: هدر برای مشخص کردن کاربر احراز هویت شده
        test_username = request.META.get("HTTP_X_TEST_USER")
        if test_username:
            if test_username in anon_usernames:
                raise exceptions.AuthenticationFailed(
                    f"Test user {test_username} is not allowed"
                )
            user = active_users.filter(username=test_username).first()
            if not user:
                raise exceptions.AuthenticationFailed(
                    f"Test user {test_username} not found"
                )
            return (user, None)

        # Only allow passwordless superuser fallback in DEBUG or automated test runs
        if not (getattr(settings, "DEBUG", False) or getattr(settings, "IS_TESTING", False)):
            raise exceptions.AuthenticationFailed(
                "X-Test-User header is required when using Static API Key authentication."
            )

        # EN: Fallback to the first active superuser, then staff user (dev/test only)
        # FA: جایگزین به اولین ابرکاربر یا کاربر ادمین فعال (فقط در محیط توسعه/تست)
        user = (
            active_users.filter(is_superuser=True).order_by("id").first()
            or active_users.filter(is_staff=True).order_by("id").first()
        )
        if not user:
            return None

        return (user, None)

    def authenticate_header(self, request):
        return 'Bearer realm="api"'


class StaticAPIKeyAuthenticationExtension(OpenApiAuthenticationExtension):
    """
    EN: OpenAPI extension for StaticAPIKeyAuthentication to document X-API-Key and X-Test-User headers.
    FA: افزونه OpenAPI برای StaticAPIKeyAuthentication جهت مستندسازی هدرهای X-API-Key و X-Test-User.
    """

    target_class = "common.authentication.StaticAPIKeyAuthentication"
    name = "StaticAPIKeyAuth"

    def get_security_definition(self, auto_schema):
        return {
            "type": "apiKey",
            "in": "header",
            "name": "X-API-Key",
            "description": "Enter your static API key. Optionally use X-Test-User header to simulate a specific user.",
        }

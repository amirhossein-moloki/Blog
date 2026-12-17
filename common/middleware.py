"""
EN: BDR Maintenance Middleware and API Security/Cache-Safety Middleware.
FA: میان‌افزارهای تعمیرات سیستم و امنیت/کش پاسخ‌های API.
"""

from django.conf import settings
from django.http import JsonResponse
from django.utils.cache import patch_vary_headers

from common.bdr.maintenance_lock import MaintenanceLockManager


class BDRMaintenanceMiddleware:
    """
    EN: Middleware that returns HTTP 503 Service Unavailable when a maintenance lock is active.
    FA: میان‌افزاری که در صورت فعال بودن قفل تعمیرات سیستم، خطای ۵۰۳ را به کاربران بازمی‌گرداند.
    """

    def __init__(self, get_response):
        self.get_response = get_response
        self.lock_manager = MaintenanceLockManager()

    def __call__(self, request):
        if self.lock_manager.is_locked():
            return JsonResponse(
                {
                    "data": None,
                    "detail": "System restoration in progress",
                    "code": "SERVICE_UNAVAILABLE",
                    "messagesList": ["System restoration in progress"],
                },
                status=503,
            )
        return self.get_response(request)


class APISecurityCacheMiddleware:
    """
    Ensure /api/ error, auth, and credentialed responses are never publicly cached
    and prevent shared CDNs from serving cross-origin cached responses across Origins.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)

        if not getattr(request, "path", "").startswith("/api/"):
            return response

        patch_vary_headers(response, ("Origin", "Authorization"))

        user = getattr(request, "user", None)
        is_authenticated = bool(user and getattr(user, "is_authenticated", False))
        has_credentials = bool(
            request.META.get("HTTP_AUTHORIZATION")
            or request.META.get("HTTP_X_API_KEY")
            or is_authenticated
        )
        is_auth_endpoint = request.path.startswith(("/api/token/", "/api/auth/"))
        is_unsafe_method = request.method not in ("GET", "HEAD", "OPTIONS")

        if (
            response.status_code >= 400
            or is_auth_endpoint
            or has_credentials
            or is_unsafe_method
        ):
            response["Cache-Control"] = "private, no-store, no-cache, must-revalidate"
            response["Pragma"] = "no-cache"
            return response

        has_origin = bool(request.META.get("HTTP_ORIGIN"))
        allows_wildcard = bool(
            getattr(settings, "CORS_ALLOW_ALL_ORIGINS", False)
            and not getattr(settings, "CORS_ALLOW_CREDENTIALS", False)
        )
        if has_origin and not allows_wildcard:
            cc = response.get("Cache-Control", "")
            if "public" in cc or "s-maxage" in cc:
                response["Cache-Control"] = "private, max-age=120"

        return response

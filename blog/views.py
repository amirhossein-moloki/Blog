from django.db import connections
from django.db.utils import OperationalError
from django.http import HttpResponse, JsonResponse
from django.views.csrf import csrf_failure as default_csrf_failure

from common.cache import cache_manager


def _json_error_response(detail: str, code: str, status_code: int) -> JsonResponse:
    """Return a standardized JSON error response for non-DRF Django views/handlers."""
    response = JsonResponse(
        {
            "data": None,
            "detail": detail,
            "code": code,
            "messagesList": [detail],
        },
        status=status_code,
    )
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Cache-Control"] = "private, no-store, no-cache, must-revalidate"
    response["Pragma"] = "no-cache"
    return response


def _wants_json_error(request) -> bool:
    path = getattr(request, "path", "") or ""
    accept = (request.META.get("HTTP_ACCEPT", "") or "").lower()
    content_type = (request.META.get("CONTENT_TYPE", "") or "").lower()
    return (
        path.startswith("/api/")
        or "application/json" in accept
        or "application/json" in content_type
    )


def robots_txt_view(request):
    """
    EN: Prevent search engines from crawling or indexing the headless CMS API origin directly.
    FA: جلوگیری از خزش و ایندکس مستقیم دامنه بک‌اند headless وبلاگ توسط موتورهای جست‌وجو.
    """
    response = HttpResponse(
        "User-agent: *\nDisallow: /\n",
        content_type="text/plain; charset=utf-8",
    )
    response["X-Robots-Tag"] = "noindex, nofollow"
    return response


def health_check(request):
    """
    EN:
    Enhanced health check endpoint that verifies database and Redis connectivity.
    Returns 200 if both are healthy, 503 otherwise.

    FA:
    اندپوینت ارتقا یافته بررسی سلامت که اتصال پایگاه داده و Redis را تایید می‌کند.
    اگر هر دو سالم باشند کد ۲۰۰ و در غیر این صورت کد ۵۰۳ برمی‌گرداند.
    """
    health_status = {
        "status": "healthy",
        "services": {
            "database": "unknown",
            "redis": "unknown",
        },
    }
    is_healthy = True

    # EN: Check Database connectivity
    # FA: بررسی اتصال پایگاه داده
    try:
        db_conn = connections["default"]
        db_conn.cursor()
        health_status["services"]["database"] = "healthy"
    except OperationalError:
        health_status["services"]["database"] = "unhealthy"
        is_healthy = False
    except Exception as e:
        health_status["services"]["database"] = f"error: {str(e)}"
        is_healthy = False

    # EN: Check Redis (Cache) connectivity
    # FA: بررسی اتصال Redis (کش)
    try:
        cache_manager.set("health_check", "ok", soft_ttl_sec=1, hard_ttl_sec=2)
        if cache_manager.get("health_check") == "ok":
            health_status["services"]["redis"] = "healthy"
        else:
            health_status["services"]["redis"] = "unhealthy"
            is_healthy = False
    except Exception as e:
        health_status["services"]["redis"] = f"error: {str(e)}"
        is_healthy = False

    if not is_healthy:
        health_status["status"] = "unhealthy"
        return JsonResponse(health_status, status=503)

    return JsonResponse(health_status)


def bad_request_view(request, exception=None):
    """Custom 400 Bad Request JSON handler."""
    return _json_error_response("Bad request.", "BAD_REQUEST", 400)


def permission_denied_view(request, exception=None):
    """Custom 403 Permission Denied JSON handler."""
    return _json_error_response(
        "You do not have the required permissions to perform this operation.",
        "PERMISSION_DENIED",
        403,
    )


def page_not_found_view(request, exception=None):
    """
    EN:
    Custom view to handle 404 Not Found errors without an external redirect.
    FA:
    نمای سفارشی برای مدیریت خطاهای ۴۰۴ با کد وضعیت ۴۰۴ واقعی و هدر noindex.
    """
    message = (
        "The requested API endpoint was not found."
        if request.path.startswith("/api/")
        else "The requested page was not found."
    )
    return _json_error_response(message, "NOT_FOUND", 404)


def server_error_view(request):
    """Custom 500 Internal Server Error JSON handler."""
    return _json_error_response(
        "An unexpected error occurred on the server. Please try again later.",
        "INTERNAL_SERVER_ERROR",
        500,
    )


def csrf_failure_view(request, reason=""):
    """Return JSON on API CSRF failures while preserving Django Admin HTML CSRF behavior."""
    if _wants_json_error(request):
        detail = "CSRF verification failed. Request aborted."
        if reason:
            detail = f"CSRF verification failed: {reason}"
        return _json_error_response(detail, "CSRF_FAILED", 403)
    return default_csrf_failure(request, reason=reason)


def axes_lockout_response(request, credentials=None):
    """Return JSON 429 on API lockouts and plain 403 on non-API/admin lockouts."""
    if _wants_json_error(request):
        return _json_error_response(
            "Account locked due to too many failed login attempts. Please try again later.",
            "ACCOUNT_LOCKED",
            429,
        )
    response = HttpResponse(
        "Account locked: too many login attempts. Please try again later.",
        status=403,
    )
    response["Cache-Control"] = "private, no-store, no-cache, must-revalidate"
    response["Pragma"] = "no-cache"
    return response

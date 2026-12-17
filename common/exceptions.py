import logging
import re

from django.conf import settings
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    NotAuthenticated,
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError

# EN: Get an instance of a logger
# FA: دریافت یک نمونه از logger
logger = logging.getLogger(__name__)


def _normalize_error_code(raw_code, default: str = "ERROR") -> str:
    """Normalize DRF / SimpleJWT error codes into UPPER_SNAKE_CASE strings."""
    if isinstance(raw_code, dict):
        for val in raw_code.values():
            candidate = _normalize_error_code(val, "")
            if candidate:
                return candidate
        return default
    if isinstance(raw_code, (list, tuple)):
        for val in raw_code:
            candidate = _normalize_error_code(val, "")
            if candidate:
                return candidate
        return default
    if raw_code is None:
        return default
    normalized = re.sub(r"[^A-Za-z0-9]+", "_", str(raw_code).strip()).strip("_").upper()
    return normalized or default


def _stringify_nested(value):
    """Recursively convert DRF ErrorDetail / lazy strings inside dicts and lists to plain str."""
    if isinstance(value, dict):
        return {str(k): _stringify_nested(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_stringify_nested(item) for item in value]
    if isinstance(value, tuple):
        return [_stringify_nested(item) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def _extract_detail_and_messages(detail):
    """Extract (primary_detail_str, messages_list) from DRF exception detail."""
    messages_list = []
    if isinstance(detail, list):
        messages_list = [str(item) for item in detail]
        primary_detail = messages_list[0] if messages_list else "Request failed."
    elif isinstance(detail, dict):
        if "detail" in detail and isinstance(detail["detail"], (str, bytes)) or (
            "detail" in detail and not isinstance(detail["detail"], (list, dict))
        ):
            primary_detail = str(detail["detail"])
            messages_list = [primary_detail]
        else:
            for field, errors in detail.items():
                if isinstance(errors, list):
                    for error in errors:
                        messages_list.append(f"{field}: {error}")
                else:
                    messages_list.append(f"{field}: {errors}")
            primary_detail = messages_list[0] if messages_list else "Validation error."
    else:
        primary_detail = str(detail)
        messages_list = [primary_detail]
    return primary_detail, messages_list


def custom_exception_handler(exc, context):
    """
    EN:
    Custom exception handler for DRF views.
    This function handles standard DRF errors, JWT errors, and general Python errors,
    returning a standardized JSON response format with detail/code and HTTP 401 for auth failures.

    FA:
    مدیریت‌کننده استثنای سفارشی برای Viewهای DRF.
    این تابع خطاهای استاندارد DRF، خطاهای JWT و خطاهای عمومی پایتون را مدیریت کرده
    و یک پاسخ JSON با ساختار استاندارد بازمی‌گرداند.
    """
    drf_response = exception_handler(exc, context)
    token_messages = None

    if isinstance(exc, (InvalidToken, TokenError)):
        status_code = status.HTTP_401_UNAUTHORIZED
        error_code = "TOKEN_NOT_VALID"
        raw_detail = getattr(exc, "detail", None)
        if isinstance(raw_detail, dict):
            if "messages" in raw_detail:
                token_messages = _stringify_nested(raw_detail["messages"])
            raw_msg = raw_detail.get("detail") or getattr(exc, "default_detail", "Token is invalid or expired")
            primary_detail = str(raw_msg)
        elif raw_detail is not None:
            primary_detail = str(raw_detail)
        else:
            primary_detail = str(exc) or "Token is invalid or expired"
        messages_list = [primary_detail]
    elif isinstance(exc, NotAuthenticated):
        status_code = status.HTTP_401_UNAUTHORIZED
        error_code = "NOT_AUTHENTICATED"
        primary_detail = "Authentication not performed. Please log in to your account first."
        messages_list = [primary_detail]
    elif isinstance(exc, AuthenticationFailed):
        status_code = status.HTTP_401_UNAUTHORIZED
        raw_detail = getattr(exc, "detail", None)
        if isinstance(raw_detail, dict):
            if "messages" in raw_detail:
                token_messages = _stringify_nested(raw_detail["messages"])
            raw_code = raw_detail.get("code") or exc.get_codes()
            error_code = _normalize_error_code(raw_code, "AUTHENTICATION_FAILED")
            if error_code == "TOKEN_NOT_VALID":
                error_code = "TOKEN_NOT_VALID"
            primary_detail = str(
                raw_detail.get("detail") or "Authentication credentials were invalid."
            )
            messages_list = [primary_detail]
        else:
            error_code = _normalize_error_code(exc.get_codes(), "AUTHENTICATION_FAILED")
            primary_detail, messages_list = _extract_detail_and_messages(raw_detail)
    elif isinstance(exc, PermissionDenied):
        status_code = status.HTTP_403_FORBIDDEN
        error_code = "PERMISSION_DENIED"
        primary_detail = "You do not have the required permissions to perform this operation."
        messages_list = [primary_detail]
    elif isinstance(exc, (NotFound, Http404)):
        status_code = status.HTTP_404_NOT_FOUND
        error_code = "NOT_FOUND"
        primary_detail = "The requested entity was not found."
        messages_list = [primary_detail]
    elif isinstance(exc, ValidationError):
        status_code = exc.status_code
        error_code = "VALIDATION_ERROR"
        primary_detail, messages_list = _extract_detail_and_messages(exc.detail)
        if not messages_list:
            primary_detail = "Validation error."
    elif isinstance(exc, APIException):
        status_code = exc.status_code
        error_code = _normalize_error_code(
            exc.get_codes(), getattr(exc, "default_code", "API_ERROR")
        )
        primary_detail, messages_list = _extract_detail_and_messages(exc.detail)
    else:
        view = context.get("view") if context else None
        req = context.get("request") if context else None
        logger.error(
            "Internal Server Error: %s",
            str(exc),
            exc_info=True,
            extra={
                "view": view.__class__.__name__ if view is not None else "unknown",
                "request_path": getattr(req, "path", ""),
                "request_method": getattr(req, "method", ""),
            },
        )

        if settings.DEBUG:
            primary_detail = f"Internal server error: {str(exc)}"
        else:
            primary_detail = (
                "An unexpected error occurred on the server. Please try again later."
            )
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        error_code = "INTERNAL_SERVER_ERROR"
        messages_list = [primary_detail]

    custom_response_data = {
        "data": None,
        "detail": primary_detail,
        "code": error_code,
        "messagesList": messages_list,
    }
    if token_messages is not None:
        custom_response_data["messages"] = token_messages

    response = Response(custom_response_data, status=status_code)

    if drf_response is not None:
        for header in ("WWW-Authenticate", "Retry-After", "Allow"):
            if header in drf_response:
                response[header] = drf_response[header]

    if status_code == status.HTTP_401_UNAUTHORIZED and "WWW-Authenticate" not in response:
        response["WWW-Authenticate"] = 'Bearer realm="api"'

    response["Cache-Control"] = "private, no-store, no-cache, must-revalidate"
    response["Pragma"] = "no-cache"
    return response

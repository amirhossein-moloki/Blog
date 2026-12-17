from django.contrib.auth import get_user_model
from django.http import Http404
from django.test import RequestFactory, TestCase
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    NotAuthenticated,
    PermissionDenied,
)
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import InvalidToken

from common.exceptions import custom_exception_handler

User = get_user_model()


class ExceptionHandlerTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.view = APIView()

    def test_not_authenticated_handler(self):
        exc = NotAuthenticated()
        request = self.factory.get("/")
        context = {"view": self.view, "request": request}
        response = custom_exception_handler(exc, context)

        self.assertEqual(response.status_code, 401)
        self.assertIn("Authentication not performed", response.data["messagesList"][0])

    def test_permission_denied_handler(self):
        exc = PermissionDenied()
        request = self.factory.get("/")
        context = {"view": self.view, "request": request}
        response = custom_exception_handler(exc, context)

        self.assertEqual(response.status_code, 403)
        self.assertIn("required permissions", response.data["messagesList"][0])

    def test_not_found_handler(self):
        exc = Http404()
        request = self.factory.get("/")
        context = {"view": self.view, "request": request}
        response = custom_exception_handler(exc, context)

        self.assertEqual(response.status_code, 404)
        self.assertIn("not found", response.data["messagesList"][0])

    def test_generic_api_exception(self):
        exc = APIException("Some error")
        request = self.factory.get("/")
        context = {"view": self.view, "request": request}
        response = custom_exception_handler(exc, context)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.data["messagesList"], ["Some error"])

    def test_non_api_exception(self):
        exc = ValueError("Fatal error")
        request = self.factory.get("/")
        context = {"view": self.view, "request": request}
        # This will trigger logger and return 500
        with self.settings(DEBUG=False):
            response = custom_exception_handler(exc, context)
            self.assertEqual(response.status_code, 500)
            self.assertIn("unexpected error occurred", response.data["messagesList"][0])

        with self.settings(DEBUG=True):
            response = custom_exception_handler(exc, context)
            self.assertEqual(response.status_code, 500)
            self.assertIn("Fatal error", response.data["messagesList"][0])

    def test_invalid_token_returns_401_with_token_not_valid_code(self):
        exc = InvalidToken(
            {
                "detail": "Given token not valid for any token type",
                "code": "token_not_valid",
                "messages": [
                    {
                        "token_class": "AccessToken",
                        "token_type": "access",
                        "message": "Token is expired",
                    }
                ],
            }
        )
        request = self.factory.get("/")
        context = {"view": self.view, "request": request}
        response = custom_exception_handler(exc, context)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["code"], "TOKEN_NOT_VALID")
        self.assertEqual(
            response.data["detail"], "Given token not valid for any token type"
        )
        self.assertEqual(
            response.data["messagesList"],
            ["Given token not valid for any token type"],
        )
        self.assertEqual(response.data["messages"][0]["message"], "Token is expired")
        self.assertIn("Bearer", response["WWW-Authenticate"])
        self.assertIn("no-store", response["Cache-Control"])

    def test_authentication_failed_forced_to_401_even_if_status_mutated(self):
        exc = AuthenticationFailed("Invalid token")
        exc.status_code = 403
        request = self.factory.get("/")
        context = {"view": self.view, "request": request}
        response = custom_exception_handler(exc, context)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["code"], "AUTHENTICATION_FAILED")
        self.assertIn("Bearer", response["WWW-Authenticate"])

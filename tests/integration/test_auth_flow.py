from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.test import RequestFactory, override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from blog.views import axes_lockout_response, csrf_failure_view
from posts.factories import ArticleFactory
from users.models import User


class AuthFlowIntegrationTest(APITestCase):
    def test_full_auth_flow_static_api_key(self):
        # Create a superuser for the static API key to authenticate as
        User.objects.create_superuser(
            username="admin", email="admin@example.com", password="Password123!"
        )

        api_key = settings.STATIC_API_KEY
        self.client.credentials(HTTP_X_API_KEY=api_key)

        me_url = reverse("user-me")
        response = self.client.get(me_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)

        user_data = response.data.get("data", response.data)
        self.assertEqual(user_data["username"], "admin")

    def test_invalid_api_key(self):
        self.client.credentials(HTTP_X_API_KEY="wrong-key")
        me_url = reverse("user-me")
        response = self.client.get(me_url)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        payload = response.json()
        self.assertEqual(payload["code"], "AUTHENTICATION_FAILED")
        self.assertIn("detail", payload)


@override_settings(
    CORS_ALLOWED_ORIGINS=["https://sayra-booking.ir", "https://www.sayra-booking.ir"],
    CORS_ALLOW_ALL_ORIGINS=False,
    CORS_ALLOW_CREDENTIALS=True,
    DEBUG=False,
    SECURE_SSL_REDIRECT=False,
)
class JWTAuthCORSAndErrorFlowTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="blogreader",
            email="reader@example.com",
            password="StrongPassword123!",
            is_staff=False,
        )
        self.origin = "https://sayra-booking.ir"
        self.www_origin = "https://www.sayra-booking.ir"
        self.me_url = reverse("user-me")
        self.users_url = reverse("user-list")
        self.token_url = reverse("token_obtain_pair")
        self.refresh_url = reverse("token_refresh")

    def _assert_cors_headers(self, response, expected_origin):
        self.assertEqual(response.headers.get("Access-Control-Allow-Origin"), expected_origin)
        self.assertEqual(response.headers.get("Access-Control-Allow-Credentials"), "true")

    def test_valid_jwt_access_token_returns_200_with_cors_and_private_cache(self):
        refresh = RefreshToken.for_user(self.user)
        response = self.client.get(
            self.me_url,
            HTTP_ORIGIN=self.origin,
            HTTP_AUTHORIZATION=f"Bearer {str(refresh.access_token)}",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("application/json", response.headers["Content-Type"])
        self._assert_cors_headers(response, self.origin)
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))
        vary = response.headers.get("Vary", "").lower()
        self.assertIn("origin", vary)
        self.assertIn("authorization", vary)
        self.assertEqual(response.json()["data"]["username"], "blogreader")

    def test_expired_jwt_access_token_returns_401_json_with_cors_and_token_not_valid(self):
        expired_access = AccessToken.for_user(self.user)
        expired_access.set_exp(lifetime=timedelta(seconds=-10))

        response = self.client.get(
            self.me_url,
            HTTP_ORIGIN=self.origin,
            HTTP_AUTHORIZATION=f"Bearer {str(expired_access)}",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("application/json", response.headers["Content-Type"])
        self._assert_cors_headers(response, self.origin)
        self.assertIn("Bearer", response.headers.get("WWW-Authenticate", ""))
        self.assertIn("no-store", response.headers.get("Cache-Control", ""))

        payload = response.json()
        self.assertIsNone(payload["data"])
        self.assertEqual(payload["code"], "TOKEN_NOT_VALID")
        self.assertTrue(payload["detail"])
        self.assertTrue(payload["messagesList"])

    def test_invalid_jwt_access_token_returns_401_json_with_cors(self):
        response = self.client.get(
            self.me_url,
            HTTP_ORIGIN=self.www_origin,
            HTTP_AUTHORIZATION="Bearer not.a.valid.jwt",
        )
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("application/json", response.headers["Content-Type"])
        self._assert_cors_headers(response, self.www_origin)
        self.assertEqual(response.json()["code"], "TOKEN_NOT_VALID")

    def test_missing_token_returns_401_json_with_cors(self):
        response = self.client.get(self.me_url, HTTP_ORIGIN=self.origin)
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertIn("application/json", response.headers["Content-Type"])
        self._assert_cors_headers(response, self.origin)
        self.assertEqual(response.json()["code"], "NOT_AUTHENTICATED")

    def test_valid_non_staff_jwt_on_staff_endpoint_returns_403_json_with_cors(self):
        refresh = RefreshToken.for_user(self.user)
        response = self.client.get(
            self.users_url,
            HTTP_ORIGIN=self.origin,
            HTTP_AUTHORIZATION=f"Bearer {str(refresh.access_token)}",
        )
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertIn("application/json", response.headers["Content-Type"])
        self._assert_cors_headers(response, self.origin)
        self.assertEqual(response.json()["code"], "PERMISSION_DENIED")

    def test_token_refresh_preflight_valid_expired_invalid_and_empty_body(self):
        preflight = self.client.options(
            self.refresh_url,
            HTTP_ORIGIN=self.www_origin,
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="POST",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,content-type",
        )
        self.assertEqual(preflight.status_code, status.HTTP_200_OK)
        self._assert_cors_headers(preflight, self.www_origin)
        self.assertIn(
            "authorization",
            preflight.headers.get("Access-Control-Allow-Headers", "").lower(),
        )

        # Valid refresh -> 200 and refreshed access token works
        login_res = self.client.post(
            self.token_url,
            {"username": "blogreader", "password": "StrongPassword123!"},
            format="json",
            HTTP_ORIGIN=self.origin,
        )
        self.assertEqual(login_res.status_code, status.HTTP_200_OK)
        refresh_token = login_res.json()["data"]["refresh"]

        refresh_res = self.client.post(
            self.refresh_url,
            {"refresh": refresh_token},
            format="json",
            HTTP_ORIGIN=self.origin,
        )
        self.assertEqual(refresh_res.status_code, status.HTTP_200_OK)
        self._assert_cors_headers(refresh_res, self.origin)
        self.assertIn("no-store", refresh_res.headers.get("Cache-Control", ""))
        new_access = refresh_res.json()["data"]["access"]

        me_res = self.client.get(
            self.me_url,
            HTTP_ORIGIN=self.origin,
            HTTP_AUTHORIZATION=f"Bearer {new_access}",
        )
        self.assertEqual(me_res.status_code, status.HTTP_200_OK)

        # Expired refresh -> 401 TOKEN_NOT_VALID
        expired_refresh = RefreshToken.for_user(self.user)
        expired_refresh.set_exp(lifetime=timedelta(seconds=-10))
        expired_res = self.client.post(
            self.refresh_url,
            {"refresh": str(expired_refresh)},
            format="json",
            HTTP_ORIGIN=self.origin,
        )
        self.assertEqual(expired_res.status_code, status.HTTP_401_UNAUTHORIZED)
        self._assert_cors_headers(expired_res, self.origin)
        self.assertEqual(expired_res.json()["code"], "TOKEN_NOT_VALID")

        # Invalid refresh -> 401 TOKEN_NOT_VALID
        invalid_res = self.client.post(
            self.refresh_url,
            {"refresh": "invalid.refresh.token"},
            format="json",
            HTTP_ORIGIN=self.origin,
        )
        self.assertEqual(invalid_res.status_code, status.HTTP_401_UNAUTHORIZED)
        self._assert_cors_headers(invalid_res, self.origin)
        self.assertEqual(invalid_res.json()["code"], "TOKEN_NOT_VALID")

        # Empty body -> 400 VALIDATION_ERROR
        empty_res = self.client.post(
            self.refresh_url,
            {},
            format="json",
            HTTP_ORIGIN=self.origin,
        )
        self.assertEqual(empty_res.status_code, status.HTTP_400_BAD_REQUEST)
        self._assert_cors_headers(empty_res, self.origin)
        self.assertEqual(empty_res.json()["code"], "VALIDATION_ERROR")

    def test_404_and_500_api_errors_return_json_with_cors_and_cross_origin_cache_protection(self):
        not_found = self.client.get("/api/does-not-exist/", HTTP_ORIGIN=self.origin)
        self.assertEqual(not_found.status_code, status.HTTP_404_NOT_FOUND)
        self.assertIn("application/json", not_found.headers["Content-Type"])
        self._assert_cors_headers(not_found, self.origin)
        self.assertEqual(not_found.json()["code"], "NOT_FOUND")

        refresh = RefreshToken.for_user(self.user)
        with patch("users.views.UserViewSet.me", side_effect=RuntimeError("boom")):
            err_500 = self.client.get(
                self.me_url,
                HTTP_ORIGIN=self.origin,
                HTTP_AUTHORIZATION=f"Bearer {str(refresh.access_token)}",
            )
        self.assertEqual(err_500.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        self.assertIn("application/json", err_500.headers["Content-Type"])
        self._assert_cors_headers(err_500, self.origin)
        self.assertEqual(err_500.json()["code"], "INTERNAL_SERVER_ERROR")

        ArticleFactory(status="published")
        articles_res = self.client.get(
            reverse("posts:article-list"),
            HTTP_ORIGIN=self.www_origin,
        )
        self.assertEqual(articles_res.status_code, status.HTTP_200_OK)
        self._assert_cors_headers(articles_res, self.www_origin)
        cache_control = articles_res.headers.get("Cache-Control", "")
        self.assertIn("private", cache_control)
        self.assertNotIn("public", cache_control)
        self.assertNotIn("s-maxage", cache_control)

    def test_csrf_failure_and_axes_lockout_return_json_on_api_paths(self):
        rf = RequestFactory()
        api_req = rf.post("/api/token/")
        csrf_res = csrf_failure_view(api_req, reason="CSRF token missing")
        self.assertEqual(csrf_res.status_code, 403)
        self.assertIn("application/json", csrf_res["Content-Type"])
        self.assertIn('"code": "CSRF_FAILED"', csrf_res.content.decode("utf-8"))

        lock_res = axes_lockout_response(api_req)
        self.assertEqual(lock_res.status_code, 429)
        self.assertIn("application/json", lock_res["Content-Type"])
        self.assertIn('"code": "ACCOUNT_LOCKED"', lock_res.content.decode("utf-8"))

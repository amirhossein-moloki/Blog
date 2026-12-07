import io
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APIRequestFactory, APITestCase

from common.authentication import StaticAPIKeyAuthentication
from interactions.models import Comment
from interactions.serializers import CommentSerializer
from medias.models import ArticleMedia, Media
from medias.services import validate_file_security
from posts.models import Article, ArticleTranslation, AuthorProfile
from posts.services import validate_and_sanitize_blocks
from users.auth_utils import should_never_lockout_staff
from users.models import User
from users.serializers import UserCreateSerializer


def _make_valid_png_bytes():
    buf = io.BytesIO()
    img = Image.new("RGB", (4, 4), color=(10, 20, 30))
    img.save(buf, format="PNG")
    return buf.getvalue()


class BlogSecurityAuditRegressionTests(APITestCase):
    def setUp(self):
        self.author_user = User.objects.create_user(
            username="qa_author",
            email="qa_author@example.com",
            password="StrongPass!98765",
        )
        self.author_profile = AuthorProfile.objects.create(
            user=self.author_user, display_name="QA Author"
        )
        self.other_user = User.objects.create_user(
            username="qa_reader",
            email="qa_reader@example.com",
            password="StrongPass!98765",
        )
        self.staff_user = User.objects.create_superuser(
            username="qa_staff",
            email="qa_staff@example.com",
            password="StrongPass!98765",
        )

    def test_static_api_key_auth_disabled_outside_debug_and_test(self):
        factory = APIRequestFactory()
        request = factory.get(
            "/api/articles/",
            HTTP_X_API_KEY=settings.STATIC_API_KEY or "dev-static-key",
            HTTP_X_TEST_USER=self.staff_user.username,
        )
        with override_settings(
            DEBUG=False,
            IS_TESTING=False,
            ENABLE_STATIC_API_KEY_AUTH=False,
            STATIC_API_KEY="secret-static-key",
        ):
            self.assertIsNone(StaticAPIKeyAuthentication().authenticate(request))

    def test_should_never_lockout_staff_is_disabled_and_weak_password_rejected(self):
        factory = APIRequestFactory()
        self.assertFalse(should_never_lockout_staff(factory.post("/admin/login/")))

        serializer = UserCreateSerializer(
            data={
                "username": "weakuser",
                "email": "weak@example.com",
                "first_name": "Weak",
                "last_name": "User",
                "password": "123",
                "password_confirm": "123",
            }
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("password", serializer.errors)

    def test_media_security_validation_ordering_permissions_and_download_guards(self):
        # Short <100 byte SVG script polyglot must fail even if renamed .jpg
        svg_payload = SimpleUploadedFile(
            "avatar.jpg",
            b"<svg><script>alert(1)</script></svg>",
            content_type="image/jpeg",
        )
        with self.assertRaises(DjangoValidationError):
            validate_file_security(svg_payload)

        # Invalid ordering param must not crash (allowlisted)
        self.client.force_authenticate(user=self.author_user)
        media_list_res = self.client.get(
            reverse("medias:media-list"), {"ordering": "invalid__injected_field"}
        )
        self.assertEqual(media_list_res.status_code, status.HTTP_200_OK)

        # Restore & purge enforce object permissions for non-owner non-staff
        png_file = SimpleUploadedFile(
            "sample.png", _make_valid_png_bytes(), content_type="image/png"
        )
        media = Media.objects.create(
            storage_key="qa_sample.png",
            url="https://cdn.example.com/qa_sample.png",
            type="image",
            mime="image/png",
            size_bytes=len(png_file.read()),
            title="qa_sample.png",
            uploaded_by=self.author_user,
            is_deleted=True,
        )
        self.client.force_authenticate(user=self.other_user)
        self.assertEqual(
            self.client.post(
                reverse("medias:media-restore", kwargs={"pk": media.pk})
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )
        self.assertEqual(
            self.client.post(
                reverse("medias:media-purge", kwargs={"pk": media.pk})
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

        # Download blocks Quarantined or draft-linked media anonymously and sets nosniff on valid published download
        from django.core.files.base import ContentFile
        from django.core.files.storage import default_storage

        saved_key = default_storage.save(
            "qa_dl_sample.png", ContentFile(_make_valid_png_bytes())
        )
        draft_article = Article.objects.create(
            author=self.author_profile, status="draft", visibility="public"
        )
        draft_media = Media.objects.create(
            storage_key=saved_key,
            url=f"https://cdn.example.com/{saved_key}",
            type="image",
            mime="image/png",
            size_bytes=64,
            title="qa_dl_sample.png",
            uploaded_by=self.author_user,
            status="Ready",
        )
        ArticleMedia.objects.create(article=draft_article, media=draft_media)
        quarantined = Media.objects.create(
            storage_key=saved_key,
            url=f"https://cdn.example.com/{saved_key}",
            type="image",
            mime="image/png",
            size_bytes=64,
            title="quarantined.png",
            uploaded_by=self.author_user,
            status="Quarantined",
        )

        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.get(
                reverse("medias:download_media", kwargs={"media_id": draft_media.pk})
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )
        self.assertEqual(
            self.client.get(
                reverse("medias:download_media", kwargs={"media_id": quarantined.pk})
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        # Publish article -> download succeeds with X-Content-Type-Options: nosniff
        draft_article.status = "published"
        draft_article.save()
        ok_dl = self.client.get(
            reverse("medias:download_media", kwargs={"media_id": draft_media.pk})
        )
        self.assertEqual(ok_dl.status_code, status.HTTP_200_OK)
        self.assertEqual(ok_dl.get("X-Content-Type-Options"), "nosniff")

    def test_comment_serializer_hardening_and_cross_article_isolation(self):
        pub_article = Article.objects.create(
            author=self.author_profile,
            status="published",
            visibility="public",
            is_active=True,
            published_at=timezone.now() - timedelta(minutes=10),
        )
        other_article = Article.objects.create(
            author=self.author_profile,
            status="published",
            visibility="public",
            is_active=True,
            published_at=timezone.now() - timedelta(minutes=10),
        )
        draft_article = Article.objects.create(
            author=self.author_profile, status="draft", visibility="public"
        )
        future_article = Article.objects.create(
            author=self.author_profile,
            status="published",
            visibility="public",
            published_at=timezone.now() + timedelta(days=2),
        )

        # Client-supplied status='approved' is ignored and HTML tags are stripped
        self.client.force_authenticate(user=self.other_user)
        comment_url = reverse("interactions:comment-list")
        create_res = self.client.post(
            comment_url,
            {
                "article": pub_article.pk,
                "content": "<b>Hello</b><script>alert(1)</script> world",
                "status": "approved",
            },
            format="json",
        )
        self.assertEqual(create_res.status_code, status.HTTP_201_CREATED)
        created = Comment.objects.get(article=pub_article, user=self.other_user)
        self.assertEqual(created.status, "pending")
        self.assertNotIn("<script", created.content)
        self.assertEqual(created.content, "Hello world")

        # Comments on draft or future-scheduled article rejected
        for target in (draft_article, future_article):
            res = self.client.post(
                comment_url,
                {"article": target.pk, "content": "Valid comment"},
                format="json",
            )
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)

        # Cross-article parent comment rejected, and replying to another user's pending comment rejected
        other_comment = Comment.objects.create(
            article=other_article,
            user=self.author_user,
            content="Other",
            status="approved",
        )
        foreign_pending = Comment.objects.create(
            article=pub_article,
            user=self.author_user,
            content="Pending by author",
            status="pending",
        )
        self.assertEqual(
            self.client.post(
                comment_url,
                {"article": pub_article.pk, "parent": other_comment.pk, "content": "x"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertEqual(
            self.client.post(
                comment_url,
                {"article": pub_article.pk, "parent": foreign_pending.pk, "content": "x"},
                format="json",
            ).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

    def test_ckeditor_upload_and_article_visibility_and_block_sanitization(self):
        upload_url = reverse("ckeditor_upload")

        # Unauthenticated upload blocked
        self.client.force_authenticate(user=None)
        self.client.logout()
        self.assertIn(
            self.client.post(upload_url, {}).status_code,
            (status.HTTP_302_FOUND, status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

        # User without authorprofile/staff blocked (Django session auth for @login_required)
        self.client.force_login(self.other_user)
        self.assertEqual(
            self.client.post(upload_url, {}).status_code, status.HTTP_403_FORBIDDEN
        )

        # Author uploading SVG disguised as .png rejected
        self.client.force_login(self.author_user)
        bad_upload = SimpleUploadedFile(
            "xss.png",
            b"<svg onload=alert(1)></svg>",
            content_type="image/svg+xml",
        )
        self.assertEqual(
            self.client.post(upload_url, {"upload": bad_upload}).status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        # Author uploading valid PNG succeeds (also covers `authorprofile` lookup fix)
        good_upload = SimpleUploadedFile(
            "valid.png", _make_valid_png_bytes(), content_type="image/png"
        )
        ok_upload = self.client.post(upload_url, {"upload": good_upload})
        self.assertEqual(ok_upload.status_code, status.HTTP_200_OK)

        # ArticleManager.published excludes inactive and future-scheduled posts
        now = timezone.now()
        active_pub = Article.objects.create(
            author=self.author_profile,
            status="published",
            is_active=True,
            visibility="public",
            published_at=now - timedelta(hours=1),
        )
        ArticleTranslation.objects.create(
            article=active_pub,
            language_code="en",
            title="Active Published",
            slug="qa-active-pub",
            excerpt="ex",
            content="body",
        )
        inactive_pub = Article.objects.create(
            author=self.author_profile,
            status="published",
            is_active=False,
            visibility="public",
            published_at=now - timedelta(hours=1),
        )
        future_pub = Article.objects.create(
            author=self.author_profile,
            status="published",
            is_active=True,
            visibility="public",
            published_at=now + timedelta(days=3),
        )
        pub_ids = set(Article.objects.published().values_list("id", flat=True))
        self.assertIn(active_pub.pk, pub_ids)
        self.assertNotIn(inactive_pub.pk, pub_ids)
        self.assertNotIn(future_pub.pk, pub_ids)

        # Block sanitization strips iframe, svg, javascript:, and data:text/html
        sanitized = validate_and_sanitize_blocks(
            [
                {
                    "id": "b1",
                    "version": 1,
                    "type": "paragraph",
                    "order": 0,
                    "data": {
                        "content": [
                            {
                                "type": "link",
                                "href": "javascript:alert(1)",
                                "value": '<p onclick="evil()">Hi</p><iframe src="https://evil.com"></iframe><svg><script>1</script></svg>',
                            },
                            {
                                "type": "link",
                                "href": "data:text/html,<script>1</script>",
                                "value": "badlink",
                            },
                        ]
                    },
                }
            ]
        )
        node0 = sanitized[0]["data"]["content"][0]
        node1 = sanitized[0]["data"]["content"][1]
        html_out = node0["value"].lower()
        self.assertNotIn("<iframe", html_out)
        self.assertNotIn("<svg", html_out)
        self.assertNotIn("<script", html_out)
        self.assertNotIn("onclick", html_out)
        self.assertEqual(node0["href"], "")
        self.assertEqual(node1["href"], "")

    def test_article_serializer_sanitizes_html_and_ckeditor_blocks_svg(self):
        from django.contrib.auth import get_user_model
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.test import RequestFactory, override_settings
        from posts.ckeditor_views import ckeditor_upload_view
        from posts.serializers import ArticleCreateUpdateSerializer

        ser = ArticleCreateUpdateSerializer()
        cleaned_content = ser.validate_content(
            '<p>Safe</p><img src=x onerror=alert(1)><script>alert(1)</script><a href="javascript:alert(2)">x</a>'
        )
        self.assertIn("<p>Safe</p>", cleaned_content)
        self.assertNotIn("<script", cleaned_content.lower())
        self.assertNotIn("onerror", cleaned_content.lower())
        self.assertNotIn("javascript:", cleaned_content.lower())

        cleaned_excerpt = ser.validate_excerpt('<svg onload="alert(1)"></svg>Hello')
        self.assertNotIn("<svg", cleaned_excerpt.lower())
        self.assertIn("Hello", cleaned_excerpt)

        User = get_user_model()
        staff_user, _ = User.objects.get_or_create(
            username="sec_staff_tester", defaults={"is_staff": True}
        )
        if not staff_user.is_staff:
            staff_user.is_staff = True
            staff_user.save(update_fields=["is_staff"])

        rf = RequestFactory()
        svg_file = SimpleUploadedFile(
            "evil.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            content_type="image/svg+xml",
        )
        req = rf.post("/api/editor/upload/", {"upload": svg_file})
        req.user = staff_user
        resp = ckeditor_upload_view(req)
        self.assertEqual(resp.status_code, 400)

        with override_settings(DEBUG=False):
            import importlib
            import blog.urls as blog_urls

            importlib.reload(blog_urls)
            route_names = {getattr(p, "name", None) for p in blog_urls.urlpatterns}
            self.assertNotIn("schema", route_names)
            self.assertNotIn("swagger-ui", route_names)
        with override_settings(DEBUG=True):
            import importlib
            import blog.urls as blog_urls

            importlib.reload(blog_urls)

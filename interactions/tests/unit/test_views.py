from unittest.mock import patch

from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from interactions.models import Comment, Reaction
from posts.models import Article, ArticleTranslation, AuthorProfile
from users.models import User


class InteractionsViewSetTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="interact", password="password")
        self.admin = User.objects.create_superuser(
            username="admin", password="password", email="admin@example.com"
        )
        self.author_profile = AuthorProfile.objects.create(
            user=self.admin, display_name="Admin Author"
        )
        self.article = Article.objects.create(
            author=self.author_profile, status="published"
        )
        ArticleTranslation.objects.create(
            article=self.article,
            language_code="en",
            title="Test Article",
            slug="test-article",
            excerpt="Excerpt",
            content="Content",
        )
        self.comment = Comment.objects.create(
            article=self.article, user=self.user, content="Comment", status="approved"
        )
        self.comment_pending = Comment.objects.create(
            article=self.article, user=self.user, content="Pending", status="pending"
        )
        self.comment_url = reverse("interactions:comment-list")
        self.reaction_url = reverse("interactions:reaction-list")

    def test_comment_queryset_staff(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.comment_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data["data"] if "data" in response.data else response.data
        self.assertEqual(len(data), 2)

    def test_comment_queryset_regular(self):
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.comment_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data["data"] if "data" in response.data else response.data
        self.assertEqual(len(data), 1)

    def test_comment_queryset_regular_excludes_draft_article(self):
        draft_article = Article.objects.create(
            author=self.author_profile, status="draft"
        )
        ArticleTranslation.objects.create(
            article=draft_article,
            language_code="en",
            title="Draft Article",
            slug="draft-article-comment-test",
            excerpt="Excerpt",
            content="Content",
        )
        Comment.objects.create(
            article=draft_article,
            user=self.user,
            content="Draft Article Comment",
            status="approved",
        )
        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.comment_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data["data"] if "data" in response.data else response.data
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], self.comment.id)

    @patch("interactions.views.notify_author_on_new_comment.delay")
    def test_comment_create_mocks_celery(self, mock_notify):
        self.client.force_authenticate(user=self.user)
        data = {"article": self.article.id, "content": "New Comment"}
        response = self.client.post(self.comment_url, data)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        mock_notify.assert_called_once()

    def test_reaction_queryset_staff(self):
        ct = ContentType.objects.get_for_model(Article)
        Reaction.objects.create(
            user=self.user, content_type=ct, object_id=self.article.id, reaction="like"
        )
        self.client.force_authenticate(user=self.admin)
        response = self.client.get(self.reaction_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data["data"] if "data" in response.data else response.data
        self.assertEqual(len(data), 1)

    def test_reaction_queryset_regular(self):
        other_user = User.objects.create_user(username="other3", password="password")
        ct = ContentType.objects.get_for_model(Article)
        Reaction.objects.create(
            user=self.user, content_type=ct, object_id=self.article.id, reaction="like"
        )
        Reaction.objects.create(
            user=other_user, content_type=ct, object_id=self.article.id, reaction="like"
        )

        self.client.force_authenticate(user=self.user)
        response = self.client.get(self.reaction_url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        data = response.data["data"] if "data" in response.data else response.data
        self.assertEqual(len(data), 1)

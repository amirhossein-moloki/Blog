from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.utils import timezone
from jalali_date import datetime2jalali
from rest_framework import serializers

from .models import Comment, Reaction

User = get_user_model()


class JalaliDateTimeField(serializers.ReadOnlyField):
    """
    EN: Custom field to represent datetime in Jalali (Persian) format.
    FA: فیلد سفارشی برای نمایش تاریخ و زمان در قالب جلالی (شمسی).
    """

    def to_representation(self, value):
        """
        EN: Converts the datetime object to a Jalali date string.
        FA: تبدیل شیء datetime به رشته تاریخ جلالی.
        """
        if value:
            return datetime2jalali(value).strftime("%Y/%m/%d %H:%M:%S")
        return None


class CommentUserSerializer(serializers.ModelSerializer):
    """
    EN: Serializer for minimal User information within comments.
    FA: سریالایزر برای اطلاعات حداقلی کاربر در نظرات.
    """

    class Meta:
        model = User
        fields = ("username", "profile_picture")


class CommentSerializer(serializers.ModelSerializer):
    """
    EN: Serializer for creating and managing individual Comments.
    FA: سریالایزر برای ایجاد و مدیریت نظرات فردی.
    """

    user = serializers.PrimaryKeyRelatedField(read_only=True)
    created_at = JalaliDateTimeField()

    class Meta:
        model = Comment
        fields = ("id", "article", "user", "parent", "content", "created_at", "status")
        read_only_fields = ("id", "user", "status", "created_at", "updated_at")

    def validate_content(self, value):
        soup = BeautifulSoup(value or "", "html.parser")
        for tag in soup(["script", "style", "svg", "iframe", "object", "embed"]):
            tag.decompose()
        cleaned = soup.get_text(" ", strip=True)
        if not cleaned:
            raise serializers.ValidationError("Comment content cannot be empty.")
        return cleaned

    def validate(self, attrs):
        article = attrs.get("article") or getattr(self.instance, "article", None)
        if article is None:
            raise serializers.ValidationError({"article": "Target article is required."})

        is_future_scheduled = (
            article.published_at is not None and article.published_at > timezone.now()
        )
        if (
            article.status != "published"
            or not article.is_active
            or article.visibility not in ("public", "unlisted")
            or is_future_scheduled
        ):
            raise serializers.ValidationError(
                {"article": "Comments are only allowed on published, active articles."}
            )

        parent = attrs.get("parent")
        if parent is not None:
            if parent.article_id != article.id:
                raise serializers.ValidationError(
                    {"parent": "Parent comment must belong to the same article."}
                )
            req = self.context.get("request") if isinstance(self.context, dict) else None
            req_user = getattr(req, "user", None)
            is_self_pending = (
                parent.status == "pending"
                and req_user is not None
                and req_user.is_authenticated
                and (req_user.is_staff or req_user.id == parent.user_id)
            )
            if parent.status != "approved" and not is_self_pending:
                raise serializers.ValidationError(
                    {"parent": "Replies are only allowed on approved comments."}
                )

        return attrs


class CommentListSerializer(serializers.ModelSerializer):
    """
    EN: Serializer for listing Comments with user details and like counts.
    FA: سریالایزر برای لیست کردن نظرات به همراه جزئیات کاربر و تعداد لایک‌ها.
    """

    user = CommentUserSerializer(read_only=True)
    created_at = JalaliDateTimeField()
    likes_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Comment
        fields = ("id", "user", "content", "created_at", "parent", "likes_count")


class ReactionSerializer(serializers.ModelSerializer):
    """
    EN: Serializer for creating and managing Reactions (likes, emojis) on various objects.
    FA: سریالایزر برای ایجاد و مدیریت واکنش‌ها (لایک‌ها، اموجی‌ها) روی اشیاء مختلف.
    """

    user = serializers.HiddenField(default=serializers.CurrentUserDefault())
    created_at = JalaliDateTimeField()

    class Meta:
        model = Reaction
        fields = ("id", "user", "reaction", "content_type", "object_id", "created_at")
        validators = [
            serializers.UniqueTogetherValidator(
                queryset=Reaction.objects.all(),
                fields=("user", "content_type", "object_id", "reaction"),
                message="You have already reacted to this object with this reaction.",
            )
        ]

    def validate(self, attrs):
        """
        EN: Validates that the target object for the reaction exists.
        FA: بررسی می‌کند که شیء هدف برای واکنش وجود داشته باشد.
        """
        content_type = attrs["content_type"]
        object_id = attrs["object_id"]
        ModelClass = content_type.model_class()

        if not ModelClass.objects.filter(pk=object_id).exists():
            raise serializers.ValidationError("The target object does not exist.")

        return attrs

    def to_representation(self, instance):
        """
        EN: Customizes the representation to include the user's primary key.
        FA: نمایش سریالایزر را برای شامل شدن کلید اصلی کاربر سفارشی می‌کند.
        """
        ret = super().to_representation(instance)
        ret["user"] = instance.user.pk
        return ret

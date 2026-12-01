import re

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.fields import GenericRelation
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django_ckeditor_5.fields import CKEditor5Field

from core.base_models import BaseModel

User = get_user_model()


def generate_unique_slug(
    model_cls,
    value,
    *,
    instance=None,
    slug_field="slug",
    fallback="item",
    extra_filters=None,
    preserve_raw=False,
):
    """Generate a unique Unicode-friendly slug for `model_cls` with numeric suffixes on collision."""
    max_length = model_cls._meta.get_field(slug_field).max_length or 255
    raw = (value or "").strip()
    if preserve_raw and raw:
        base_slug = raw[:max_length].strip("-")
    else:
        base_slug = slugify(raw, allow_unicode=True)[:max_length].strip("-")

    if not base_slug:
        base_slug = fallback[:max_length]

    qs = model_cls.objects.all()
    if extra_filters:
        qs = qs.filter(**extra_filters)
    if instance is not None and instance.pk is not None:
        qs = qs.exclude(pk=instance.pk)

    candidate = base_slug
    counter = 2
    while qs.filter(**{slug_field: candidate}).exists():
        suffix = f"-{counter}"
        trimmed = base_slug[: max_length - len(suffix)].rstrip("-")
        if not trimmed:
            trimmed = fallback[: max_length - len(suffix)]
        candidate = f"{trimmed}{suffix}"
        counter += 1

    return candidate


def assign_unique_slug(
    instance,
    source_value,
    *,
    fallback="item",
    extra_filters=None,
    update_fields=None,
):
    """Populate or deduplicate `instance.slug` before saving."""
    if update_fields is not None and "slug" not in update_fields:
        return

    raw_slug = (instance.slug or "").strip()
    if raw_slug:
        instance.slug = generate_unique_slug(
            type(instance),
            raw_slug,
            instance=instance,
            fallback=fallback,
            extra_filters=extra_filters,
            preserve_raw=True,
        )
    else:
        instance.slug = generate_unique_slug(
            type(instance),
            source_value,
            instance=instance,
            fallback=fallback,
            extra_filters=extra_filters,
        )


class AuthorProfile(BaseModel):
    """
    EN:
    Extended profile for authors, linked to the User model.
    Stores professional information like bio and display name.

    FA:
    پروفایل گسترش یافته برای نویسندگان، متصل به مدل کاربر.
    اطلاعات حرفه‌ای مانند بیوگرافی و نام نمایشی را ذخیره می‌کند.
    """

    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True)
    display_name = models.CharField(max_length=255)
    bio = models.TextField(blank=True)
    avatar = models.ForeignKey(
        "medias.Media", on_delete=models.SET_NULL, null=True, blank=True
    )

    def __str__(self):
        """
        EN: Returns the display name of the author.
        FA: نام نمایشی نویسنده را بازمی‌گرداند.
        """
        return self.display_name


class Category(BaseModel):
    """
    EN:
    Represents a category for articles, supporting a hierarchical structure.
    Categories can have parent and child categories.

    FA:
    نشان‌دهنده دسته‌بندی برای مقاله‌ها، با پشتیبانی از ساختار سلسله‌مراتبی.
    دسته‌بندی‌ها می‌توانند دسته‌های والد و فرزند داشته باشند.
    """

    slug = models.SlugField(max_length=255, unique=True, allow_unicode=True, blank=True)
    name = models.CharField(max_length=255)
    parent = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="children",
    )
    description = models.TextField(blank=True)
    order = models.IntegerField(default=0)
    icon = models.ForeignKey(
        "medias.Media",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        verbose_name_plural = "Categories"

    def save(self, *args, **kwargs):
        assign_unique_slug(
            self,
            self.name,
            fallback="category",
            update_fields=kwargs.get("update_fields"),
        )
        super().save(*args, **kwargs)

    def __str__(self):
        """
        EN: Returns the name of the category.
        FA: نام دسته‌بندی را بازمی‌گرداند.
        """
        return self.name


class Tag(BaseModel):
    """
    EN: Represents a tag used to label articles for better searchability.
    FA: نشان‌دهنده برچسبی که برای برچسب‌گذاری مقاله‌ها جهت جستجوی بهتر استفاده می‌شود.
    """

    slug = models.SlugField(max_length=255, unique=True, allow_unicode=True, blank=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)

    def save(self, *args, **kwargs):
        assign_unique_slug(
            self,
            self.name,
            fallback="tag",
            update_fields=kwargs.get("update_fields"),
        )
        super().save(*args, **kwargs)

    def __str__(self):
        """
        EN: Returns the name of the tag.
        FA: نام برچسب را بازمی‌گرداند.
        """
        return self.name


class Series(BaseModel):
    """
    EN: Represents a series of articles that belong together.
    FA: نشان‌دهنده مجموعه‌ای از مقاله‌ها که به هم تعلق دارند.
    """

    ORDER_STRATEGY_CHOICES = (
        ("manual", "Manual"),
        ("by_date", "By Date"),
    )
    slug = models.SlugField(unique=True)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    order_strategy = models.CharField(
        max_length=10, choices=ORDER_STRATEGY_CHOICES, default="manual"
    )

    class Meta:
        verbose_name_plural = "Series"

    def __str__(self):
        """
        EN: Returns the title of the series.
        FA: عنوان مجموعه را بازمی‌گرداند.
        """
        return self.title

    def get_absolute_url(self):
        """
        EN: Returns the absolute URL for the series detail view.
        FA: آدرس مطلق برای نمای جزئیات مجموعه را بازمی‌گرداند.
        """
        return reverse("posts:series-detail", kwargs={"pk": self.pk})


class ArticleManager(models.Manager):
    """
    EN: Custom manager for the Article model with optimized querysets.
    FA: مدیر (Manager) سفارشی برای مدل مقاله با QuerySetهای بهینه‌سازی شده.
    """

    def get_queryset(self):
        """
        EN: Returns a queryset with select_related, prefetch_related, and annotations.
        FA: یک QuerySet شامل select_related، prefetch_related و حاشیه‌نویسی‌ها بازمی‌گرداند.
        """
        from django.db.models import Count, Q
        from django.db.models.functions import Coalesce

        return (
            super()
            .get_queryset()
            .select_related("author", "category")
            .prefetch_related("tags")
            .annotate(
                comments_count=Coalesce(
                    Count(
                        "comments",
                        filter=Q(comments__status="approved"),
                        distinct=True,
                    ),
                    0,
                ),
                likes_count=Coalesce(
                    Count(
                        "reactions",
                        filter=Q(reactions__reaction="like"),
                        distinct=True,
                    ),
                    0,
                ),
            )
        )

    def published(self):
        """
        EN: Returns only active articles that are published and past their publish timestamp.
        FA: فقط مقاله‌های فعال و منتشر شده که زمان انتشار آن‌ها فرا رسیده است را بازمی‌گرداند.
        """
        from django.utils import timezone

        return self.get_queryset().filter(
            status="published",
            is_active=True,
            visibility="public",
            published_at__lte=timezone.now(),
        )

    def with_translations(self, lang_code="fa"):
        """
        EN: Prefetches translations for the given language code and fallback translations (preferring 'fa', then 'en') without N+1 queries.
        FA: ترجمه‌ها را برای کد زبان داده شده و ترجمه‌های جایگزین (ابتدا 'fa' و سپس 'en') بدون کوئری N+1 پیش‌واکشی می‌کند.
        """
        from django.db.models import Prefetch

        return self.prefetch_related(
            Prefetch(
                "translations",
                queryset=ArticleTranslation.objects.filter(language_code=lang_code),
                to_attr="requested_translation",
            ),
            Prefetch(
                "translations",
                queryset=ArticleTranslation.objects.all(),
                to_attr="default_translation",
            ),
        )


class Article(BaseModel):
    """
    EN:
    Core model representing a blog article.
    Handles status, scheduling, and various relations.
    Content is moved to ArticleTranslation model for localization.

    FA:
    مدل اصلی نشان‌دهنده یک مقاله بلاگ.
    وضعیت، زمان‌بندی و روابط مختلف را مدیریت می‌کند.
    محتوا برای بومی‌سازی به مدل ArticleTranslation منتقل شده است.
    """

    STATUS_CHOICES = (
        ("draft", "Draft"),
        ("review", "Review"),
        ("scheduled", "Scheduled"),
        ("published", "Published"),
        ("archived", "Archived"),
    )
    VISIBILITY_CHOICES = (
        ("public", "Public"),
        ("private", "Private"),
        ("unlisted", "Unlisted"),
    )

    canonical_url = models.URLField(null=True, blank=True)
    is_hot = models.BooleanField(default=False)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="draft")
    visibility = models.CharField(
        max_length=10, choices=VISIBILITY_CHOICES, default="public"
    )
    published_at = models.DateTimeField(null=True, blank=True)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    author = models.ForeignKey(AuthorProfile, on_delete=models.CASCADE)
    category = models.ForeignKey(
        Category, on_delete=models.SET_NULL, null=True, blank=True
    )
    series = models.ForeignKey(Series, on_delete=models.SET_NULL, null=True, blank=True)
    cover_image = models.ForeignKey(
        "medias.Media",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="article_covers",
    )
    og_image = models.ForeignKey(
        "medias.Media",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="article_og_images",
    )
    views_count = models.PositiveIntegerField(default=0)
    tags = models.ManyToManyField(Tag, through="ArticleTag")
    related_articles = models.ManyToManyField("self", blank=True, symmetrical=False)

    # EN: Smart integration with Sayra Gaming Centers (manual editorial picks or Bayesian auto-ranking)
    # FA: اتصال هوشمند به گیم‌نت‌های سایرا (انتخاب دستی تحریریه یا رتبه‌بندی خودکار Bayesian)
    GAMING_CENTER_MODE_CHOICES = [
        ("none", "None"),
        ("manual", "Manual"),
        ("auto_ranking", "Auto Ranking"),
    ]
    RANKING_SORT_CHOICES = [
        ("bayesian", "Bayesian"),
        ("rating", "Rating"),
        ("reviews", "Reviews"),
        ("newest", "Newest"),
        ("price_asc", "Price Ascending"),
        ("price_desc", "Price Descending"),
    ]
    gaming_center_mode = models.CharField(
        max_length=20,
        choices=GAMING_CENTER_MODE_CHOICES,
        default="none",
        db_index=True,
    )
    ranking_city = models.CharField(
        max_length=120, blank=True, default="", db_index=True
    )
    ranking_neighborhood = models.CharField(max_length=120, blank=True, default="")
    ranking_device_type = models.CharField(max_length=40, blank=True, default="")
    ranking_limit = models.PositiveSmallIntegerField(default=10)
    ranking_min_reviews = models.PositiveSmallIntegerField(null=True, blank=True)
    ranking_bayesian_m = models.FloatField(null=True, blank=True)
    ranking_sort = models.CharField(
        max_length=20,
        choices=RANKING_SORT_CHOICES,
        default="bayesian",
    )
    include_newly_registered = models.BooleanField(default=True)

    reactions = GenericRelation(
        "interactions.Reaction",
        object_id_field="object_id",
        content_type_field="content_type",
    )

    objects = ArticleManager()

    class Meta:
        ordering = ["-published_at", "-id"]

    def __str__(self):
        """
        EN: Returns the ID and author of the article.
        FA: شناسه و نویسنده مقاله را بازمی‌گرداند.
        """
        return f"Article {self.id} by {self.author}"

    def save(self, *args, **kwargs):
        if self.status == "published" and self.published_at is None:
            self.published_at = timezone.now()
            if kwargs.get("update_fields") is not None:
                update_fields = set(kwargs["update_fields"])
                update_fields.add("published_at")
                kwargs["update_fields"] = list(update_fields)
        super().save(*args, **kwargs)
        from .services import sync_article_media

        sync_article_media(self)

    @property
    def translation(self):
        """
        EN: Returns the requested translation or falls back to 'fa', then 'en', then any available translation.
        FA: ترجمه درخواستی را برمی‌گرداند یا به ترتیب به 'fa'، 'en' یا اولین ترجمه موجود بازمی‌گردد.
        """
        if hasattr(self, "requested_translation") and self.requested_translation:
            return self.requested_translation[0]
        if hasattr(self, "default_translation") and self.default_translation:
            for preferred_lang in ("fa", "en"):
                for trans in self.default_translation:
                    if trans.language_code == preferred_lang:
                        return trans
            return self.default_translation[0]
        return (
            self.translations.filter(language_code="fa").first()
            or self.translations.filter(language_code="en").first()
            or self.translations.first()
        )


class ArticleTranslation(BaseModel):
    """
    EN: Stores localized content for an Article.
    FA: محتوای بومی‌سازی شده را برای یک مقاله ذخیره می‌کند.
    """

    article = models.ForeignKey(
        Article, on_delete=models.CASCADE, related_name="translations"
    )
    language_code = models.CharField(max_length=10, db_index=True)
    slug = models.SlugField(max_length=255, allow_unicode=True, blank=True)
    title = models.CharField(max_length=255)
    excerpt = models.TextField()
    short_description = models.TextField(blank=True, null=True)
    content = CKEditor5Field(config_name="default", blank=True, null=True)
    content_blocks = models.JSONField(default=list, blank=True)
    reading_time_sec = models.PositiveIntegerField(default=0)
    seo_title = models.CharField(max_length=255, blank=True)
    seo_description = models.TextField(blank=True)

    class Meta:
        unique_together = (("article", "language_code"), ("slug", "language_code"))
        indexes = [
            models.Index(fields=["language_code", "slug"]),
        ]

    def __str__(self):
        """
        EN: Returns the title and language code.
        FA: عنوان و کد زبان را بازمی‌گرداند.
        """
        return f"{self.title} ({self.language_code})"

    def save(self, *args, **kwargs):
        """
        EN: Overrides save to ensure unique Unicode slug, calculate reading time, and sync related media.
        FA: متد save را برای تولید اسلاگ یکتای یونیکد، محاسبه زمان مطالعه و همگام‌سازی رسانه‌های مرتبط بازنویسی می‌کند.
        """
        assign_unique_slug(
            self,
            self.title,
            fallback="article",
            extra_filters={"language_code": self.language_code},
            update_fields=kwargs.get("update_fields"),
        )
        if self.content_blocks:
            from .services import calculate_blocks_reading_time

            self.reading_time_sec = calculate_blocks_reading_time(self.content_blocks)
        elif self.content:
            # EN: Simple reading time calculation based on word count.
            # FA: محاسبه ساده زمان مطالعه بر اساس تعداد کلمات.
            words = re.findall(r"\w+", self.content)
            word_count = len(words)
            reading_time_minutes = word_count / 200  # Average reading speed
            self.reading_time_sec = int(reading_time_minutes * 60)
        else:
            self.reading_time_sec = 0

        super().save(*args, **kwargs)
        from .services import sync_article_media

        # EN: Synchronize media mentioned in the content.
        # FA: همگام‌سازی رسانه‌های ذکر شده در محتوا.
        sync_article_media(self.article)  # Sync cover/OG images
        sync_article_media(self)  # Sync in-content media


class ArticleTag(BaseModel):
    """
    EN: Through model for the many-to-many relationship between Article and Tag.
    FA: مدل میانی برای رابطه چند‌به‌چند بین مقاله و برچسب.
    """

    article = models.ForeignKey(Article, on_delete=models.CASCADE)
    tag = models.ForeignKey(Tag, on_delete=models.CASCADE)

    class Meta:
        unique_together = ("article", "tag")


class ArticleGamingCenter(BaseModel):
    """
    EN: Stores only reference ID, editorial ordering, and optional custom description
        linking a blog Article to a live Sayra GamingCenter (without duplicating mutable center data).
    FA: تنها شناسه مرجع، ترتیب نمایش و توضیح اختصاصی تحریریه را برای اتصال مقاله به گیم‌نت‌های سایرا
        نگهداری می‌کند (بدون کپی کردن داده‌های متغیر گیم‌نت).
    """

    article = models.ForeignKey(
        Article, on_delete=models.CASCADE, related_name="gaming_center_links"
    )
    gaming_center_id = models.CharField(max_length=128, db_index=True)
    display_order = models.PositiveIntegerField(default=0)
    custom_description = models.TextField(blank=True, default="")

    class Meta:
        ordering = ["display_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["article", "gaming_center_id"],
                name="uniq_article_gaming_center",
            )
        ]
        indexes = [
            models.Index(fields=["article", "display_order"]),
        ]

    def __str__(self):
        return f"Article {self.article_id} -> GamingCenter {self.gaming_center_id} (#{self.display_order})"


class Revision(BaseModel):
    """
    EN: Stores a historical revision of an article's content and metadata per language.
    FA: یک نسخه تاریخی از محتوا و متادیتای یک مقاله را به ازای هر زبان ذخیره می‌کند.
    """

    article = models.ForeignKey(Article, on_delete=models.CASCADE)
    language_code = models.CharField(max_length=10, default="en")
    editor = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    content = CKEditor5Field(config_name="default")
    title = models.CharField(max_length=255)
    excerpt = models.TextField()
    change_note = models.CharField(max_length=255, blank=True)

    def __str__(self):
        """
        EN: Returns a string representation identifying the article, language and the revision date.
        FA: نمایشی رشته‌ای شامل شناسایی مقاله، زبان و تاریخ بازنگری را بازمی‌گرداند.
        """
        return f"Revision for {self.article.id} ({self.language_code}) at {self.created_at}"


class PodcastCategory(BaseModel):
    """
    EN: Category for podcasts.
    FA: دسته‌بندی برای پادکست‌ها.
    """

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True, allow_unicode=True)
    icon = models.ForeignKey(
        "medias.Media",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )

    class Meta:
        verbose_name_plural = "Podcast Categories"

    def __str__(self):
        return self.title


class Podcast(BaseModel):
    """
    EN: Core model representing a podcast episode (audio or video).
    FA: مدل اصلی نشان‌دهنده یک اپیزود پادکست (صوتی یا ویدیویی).
    """

    MEDIA_TYPE_CHOICES = (
        ("audio", "Audio"),
        ("video", "Video"),
    )
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True, allow_unicode=True)
    category = models.ForeignKey(
        PodcastCategory, on_delete=models.CASCADE, related_name="podcasts"
    )
    episode_number = models.PositiveIntegerField()
    cover_image = models.ForeignKey(
        "medias.Media",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    audio_file = models.ForeignKey(
        "medias.Media",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    media_type = models.CharField(
        max_length=10, choices=MEDIA_TYPE_CHOICES, default="audio"
    )
    video_file = models.ForeignKey(
        "medias.Media",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    video_url = models.URLField(blank=True, null=True)
    description = CKEditor5Field(config_name="default", blank=True)
    duration = models.PositiveIntegerField(help_text="Duration in minutes")
    published_date = models.DateTimeField()
    view_count = models.PositiveIntegerField(default=0)
    related_podcasts = models.ManyToManyField("self", blank=True, symmetrical=False)

    class Meta:
        ordering = ["-published_date", "-id"]

    def __str__(self):
        return f"Episode {self.episode_number}: {self.title}"


class GalleryItem(BaseModel):
    """
    EN: Represents an image item in a slider/list with Polaroid styling.
    FA: نشان‌دهنده یک آیتم تصویری در اسلایدر/لیست با استایل پولاروید.
    """

    image = models.ForeignKey(
        "medias.Media",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    caption = models.CharField(max_length=255)
    order = models.PositiveIntegerField(default=0)
    link = models.URLField(blank=True, null=True)

    class Meta:
        ordering = ["order", "-id"]

    def __str__(self):
        return self.caption

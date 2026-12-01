"""
EN: Event-driven cache invalidation and selective warmup listeners using Django signals.
FA: شنونده‌های ابطال کش رویدادمحور و پیش‌گرم کردن انتخابی کش با استفاده از سیگنال‌های جنگو.
"""

import logging

from django.db.models.signals import post_delete, post_save

# EN: Dynamic imports to prevent circular references
# FA: ایمپورت‌های پویا برای جلوگیری از رفرنس‌های حلقوی
from .manager import cache_manager
from .services import warmup_service

logger = logging.getLogger(__name__)


def invalidate_article_cache(sender, instance, **kwargs) -> None:
    """
    EN: Invalidates related article caches across all translation slugs on save or delete of an Article.
    FA: ابطال کش‌های مرتبط با مقاله در تمام ترجمه‌ها در زمان ذخیره یا حذف مقاله.
    """
    slugs = []
    try:
        if hasattr(instance, "translations"):
            slugs = [
                s
                for s in instance.translations.values_list("slug", flat=True)
                if s
            ]
    except Exception:
        slugs = []

    if not slugs:
        slugs = [str(instance.id)]

    logger.info(f"Signal received: Invalidate cache for Article slugs: {slugs}")

    # EN: 1. Version based invalidation for list of articles and counts
    # FA: ۱. ابطال بر اساس نسخه برای لیست مقالات و شمارنده‌ها
    try:
        cache_manager.remove_by_version("articles")
        cache_manager.remove_by_version("latest_articles")
        cache_manager.remove_by_version("homepage")
        cache_manager.remove_by_version("counts")

        # EN: 2. Tag based invalidation for all translation slugs and category
        # FA: ۲. ابطال بر اساس تگ برای تمامی اسلاگ‌های ترجمه و دسته‌بندی
        for slug in slugs:
            cache_manager.invalidation.invalidate_tag(f"article_detail:{slug}")
        if getattr(instance, "category", None):
            cache_manager.invalidation.invalidate_tag(
                f"category:{instance.category.id}"
            )
    except Exception as exc:
        logger.warning(f"Failed to invalidate article cache cleanly: {exc}")

    # EN: 3. Trigger selective predictive Warmup only for active published articles
    # FA: ۳. آغاز پیش‌گرم کردن پیش‌بینانه فقط برای مقالات منتشرشده و فعال
    if (
        getattr(instance, "status", None) == "published"
        and getattr(instance, "is_active", True)
    ):
        try:
            warmup_service.warmup_after_mutation(
                article_slug=slugs[0],
                category_slug=(
                    instance.category.slug
                    if getattr(instance, "category", None)
                    else None
                ),
            )
        except Exception as exc:
            logger.warning(f"Failed to trigger article warmup after mutation: {exc}")

    # EN: 4. Trigger Next.js ISR revalidation when configured
    # FA: ۴. درخواست بازسازی کش Next.js در صورت پیکربندی
    try:
        from urllib.parse import quote
        from django.conf import settings

        if getattr(settings, "NEXT_REVALIDATE_URL", ""):
            from posts.tasks import trigger_frontend_revalidation_task

            paths = ["/blog", *(f"/blog/{quote(str(s), safe='')}" for s in slugs)]
            tags = ["blog-posts", *(f"blog-post:{s}" for s in slugs)]
            trigger_frontend_revalidation_task.delay(paths=paths, tags=tags)
    except Exception as exc:
        logger.debug(f"Skipping async frontend revalidation on signal: {exc}")


def invalidate_article_related_cache(sender, instance, **kwargs) -> None:
    """
    EN: Invalidates parent Article caches when an ArticleTranslation or ArticleGamingCenter changes.
    FA: ابطال کش مقاله والد هنگام تغییر ترجمه یا اتصال گیم‌نت.
    """
    article = getattr(instance, "article", None)
    if article is not None:
        invalidate_article_cache(sender, article, **kwargs)


def invalidate_category_cache(sender, instance, **kwargs) -> None:
    """
    EN: Invalidates category-related caches on Category mutation.
    FA: ابطال کش‌های مرتبط با دسته‌بندی در زمان تغییر دسته‌بندی.
    """
    logger.info(f"Signal received: Invalidate Category: {instance.slug}")
    try:
        cache_manager.remove_by_version("categories")
        cache_manager.remove_by_version("homepage")
        cache_manager.invalidation.invalidate_tag(f"category:{instance.id}")
        cache_manager.invalidation.invalidate_tag(f"category_detail:{instance.slug}")
    except Exception as exc:
        logger.warning(f"Failed to invalidate category cache cleanly: {exc}")

    try:
        warmup_service.warmup_after_mutation(category_slug=instance.slug)
    except Exception as exc:
        logger.warning(f"Failed to trigger category warmup after mutation: {exc}")


def invalidate_tag_cache(sender, instance, **kwargs) -> None:
    """
    EN: Invalidates tag-related caches on Tag mutation.
    FA: ابطال کش‌های مرتبط با برچسب در زمان تغییر برچسب.
    """
    logger.info(f"Signal received: Invalidate Tag: {instance.slug}")
    try:
        cache_manager.remove_by_version("tags")
        cache_manager.invalidation.invalidate_tag(f"tag:{instance.id}")
    except Exception as exc:
        logger.warning(f"Failed to invalidate tag cache cleanly: {exc}")


def invalidate_comment_cache(sender, instance, **kwargs) -> None:
    """
    EN: Invalidates comments cache for an article when a comment is added/removed.
    FA: ابطال کش نظرات یک مقاله در زمان افزودن/حذف نظر.
    """
    if instance.article:
        try:
            slug = (
                instance.article.translations.first().slug
                if hasattr(instance.article, "translations")
                and instance.article.translations.exists()
                else str(instance.article.id)
            )
        except Exception:
            slug = str(instance.article.id)

        logger.info(f"Signal received: Invalidate comments for Article: {slug}")
        try:
            cache_manager.invalidation.invalidate_tag(f"comments:{slug}")
        except Exception as exc:
            logger.warning(f"Failed to invalidate comment cache cleanly: {exc}")


# EN: Setup signal connections safely
# FA: راه‌اندازی امن اتصالات سیگنال‌ها
def register_cache_signals() -> None:
    """
    EN: Connects Django signals to cache invalidation handlers.
    FA: اتصال سیگنال‌های جنگو به مدیریت‌کننده‌های ابطال کش.
    """
    try:
        from interactions.models import Comment
        from posts.models import (
            Article,
            ArticleGamingCenter,
            ArticleTranslation,
            Category,
            Tag,
        )

        # EN: Article Signals
        # FA: سیگنال‌های مقاله
        post_save.connect(
            invalidate_article_cache, sender=Article, dispatch_uid="cache_article_save"
        )
        post_delete.connect(
            invalidate_article_cache,
            sender=Article,
            dispatch_uid="cache_article_delete",
        )
        post_save.connect(
            invalidate_article_related_cache,
            sender=ArticleTranslation,
            dispatch_uid="cache_article_translation_save",
        )
        post_delete.connect(
            invalidate_article_related_cache,
            sender=ArticleTranslation,
            dispatch_uid="cache_article_translation_delete",
        )
        post_save.connect(
            invalidate_article_related_cache,
            sender=ArticleGamingCenter,
            dispatch_uid="cache_article_gc_save",
        )
        post_delete.connect(
            invalidate_article_related_cache,
            sender=ArticleGamingCenter,
            dispatch_uid="cache_article_gc_delete",
        )

        # EN: Category Signals
        # FA: سیگنال‌های دسته‌بندی
        post_save.connect(
            invalidate_category_cache,
            sender=Category,
            dispatch_uid="cache_category_save",
        )
        post_delete.connect(
            invalidate_category_cache,
            sender=Category,
            dispatch_uid="cache_category_delete",
        )

        # EN: Tag Signals
        # FA: سیگنال‌های برچسب
        post_save.connect(
            invalidate_tag_cache, sender=Tag, dispatch_uid="cache_tag_save"
        )
        post_delete.connect(
            invalidate_tag_cache, sender=Tag, dispatch_uid="cache_tag_delete"
        )

        # EN: Comment Signals
        # FA: سیگنال‌های نظر
        post_save.connect(
            invalidate_comment_cache, sender=Comment, dispatch_uid="cache_comment_save"
        )
        post_delete.connect(
            invalidate_comment_cache,
            sender=Comment,
            dispatch_uid="cache_comment_delete",
        )

        logger.info("Enterprise Cache Signals registered successfully.")
    except Exception as e:
        logger.error(f"Failed to register Cache Signals: {e}", exc_info=True)

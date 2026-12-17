from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path

# EN: Import drf-spectacular views for API documentation.
# FA: وارد کردن نماهای drf-spectacular برای مستندات API.
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularRedocView,
    SpectacularSwaggerView,
)

from common.cache.views import CacheHealthView, CacheManagerHealthView, RedisHealthView
from posts.ckeditor_views import ckeditor_upload_view
from posts.integrations.webhook_views import SayraEventWebhookView
from users.views import TokenObtainPairView, TokenRefreshView

from .ckeditor_views import ckeditor5_upload
from .sitemaps import (
    ArticleSitemap,
    StaticViewSitemap,
)
from .views import (
    bad_request_view,
    page_not_found_view,
    permission_denied_view,
    robots_txt_view,
    server_error_view,
)

# EN: Custom JSON error handlers for the project.
# FA: مدیریت‌کننده‌های سفارشی خطا با خروجی JSON برای پروژه.
handler400 = bad_request_view
handler403 = permission_denied_view
handler404 = page_not_found_view
handler500 = server_error_view

sitemaps = {
    "articles": ArticleSitemap,
    "static": StaticViewSitemap,
}

urlpatterns = [
    path("robots.txt", robots_txt_view, name="robots_txt"),
    # EN: Sitemap XML endpoint.
    # FA: اندپوینت XML نقشه سایت.
    path(
        "sitemap.xml",
        sitemap,
        {"sitemaps": sitemaps},
        name="django.contrib.sitemaps.views.sitemap",
    ),
    # --- JWT Token Authentication ---
    path("api/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    # --- Admin Panel ---
    path(
        "ckeditor5/image_upload/",
        ckeditor5_upload,
        name="ck_editor_5_upload_file",
    ),
    path("ckeditor5/", include("django_ckeditor_5.urls")),
    path("admin/", admin.site.urls),
    # --- Third-party integrations ---
    path("api/select2/", include("django_select2.urls")),
    # --- Cache Subsystem Health Checks ---
    path("health/cache", CacheHealthView.as_view(), name="health-cache"),
    path("health/redis", RedisHealthView.as_view(), name="health-redis"),
    path(
        "health/cache-manager",
        CacheManagerHealthView.as_view(),
        name="health-cache-manager",
    ),
    # --- App URLs ---
    path("api/", include("users.urls")),
    path("api/", include("posts.urls", namespace="posts")),
    path("api/", include("medias.urls", namespace="medias")),
    path("api/", include("interactions.urls", namespace="interactions")),
    path(
        "api/integrations/webhooks/sayra-events/",
        SayraEventWebhookView.as_view(),
        name="sayra-event-webhook",
    ),
    path("api/editor/upload/", ckeditor_upload_view, name="ckeditor_upload"),
]

# --- Debug Tools & Static/Media ---
if settings.DEBUG:
    urlpatterns += [
        path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
        path(
            "api/schema/swagger-ui/",
            SpectacularSwaggerView.as_view(url="/blog/api/schema/"),
            name="swagger-ui",
        ),
        path(
            "api/schema/redoc/",
            SpectacularRedocView.as_view(url="/blog/api/schema/"),
            name="redoc",
        ),
    ]
if settings.DEBUG:
    if "silk" in settings.INSTALLED_APPS:
        # EN: Include Silk profiling tool only when enabled in INSTALLED_APPS.
        # FA: شامل کردن ابزار پروفایلینگ Silk تنها در صورت فعال بودن در INSTALLED_APPS.
        urlpatterns += [path("api/silk/", include("silk.urls", namespace="silk"))]
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

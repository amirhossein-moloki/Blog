import logging

from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import OpenApiResponse, extend_schema, inline_serializer
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
)
from rest_framework_simplejwt.views import (
    TokenObtainPairView as BaseTokenObtainPairView,
    TokenRefreshView as BaseTokenRefreshView,
)

from .models import User
from .permissions import IsAdminUser, IsOwnerOrAdmin
from .serializers import (
    CustomTokenObtainPairSerializer,
    UserCreateSerializer,
    UserReadOnlySerializer,
    UserSerializer,
)

logger = logging.getLogger(__name__)


class StandardErrorResponseSerializer(serializers.Serializer):
    """Standardized error response schema returned by custom_exception_handler."""

    data = serializers.JSONField(allow_null=True, default=None)
    detail = serializers.CharField()
    code = serializers.CharField()
    messagesList = serializers.ListField(child=serializers.CharField())


class TokenObtainPairView(BaseTokenObtainPairView):
    """JWT token obtain pair view with documented 400/401 JSON error responses."""

    @extend_schema(
        responses={
            200: inline_serializer(
                name="StdTokenObtainPairViewPostTokenObtainPairSerializer200",
                fields={
                    "data": TokenObtainPairSerializer(),
                    "messagesList": serializers.ListField(
                        child=serializers.CharField(), default=[]
                    ),
                },
            ),
            400: StandardErrorResponseSerializer,
            401: StandardErrorResponseSerializer,
        }
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class TokenRefreshView(BaseTokenRefreshView):
    """JWT token refresh view with documented 400/401 JSON error responses."""

    @extend_schema(
        responses={
            200: inline_serializer(
                name="StdTokenRefreshViewPostTokenRefreshSerializer200",
                fields={
                    "data": TokenRefreshSerializer(),
                    "messagesList": serializers.ListField(
                        child=serializers.CharField(), default=[]
                    ),
                },
            ),
            400: StandardErrorResponseSerializer,
            401: StandardErrorResponseSerializer,
        }
    )
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class TokenObtainPairResponseSerializer(serializers.Serializer):
    """
    EN: Response serializer for JWT token pair.
    FA: سریالایزر پاسخ برای جفت توکن JWT.
    """

    access = serializers.CharField()
    refresh = serializers.CharField()


class CustomTokenObtainPairView(BaseTokenObtainPairView):
    """
    EN: Custom JWT token obtain view restricted to staff users for administrative login.
    FA: View سفارشی دریافت توکن JWT محدود به کاربران کارمند برای ورود مدیریتی.
    """

    serializer_class = CustomTokenObtainPairSerializer

    @extend_schema(
        responses={
            200: TokenObtainPairResponseSerializer,
            400: StandardErrorResponseSerializer,
            403: OpenApiResponse(
                response=StandardErrorResponseSerializer,
                description="Access restricted to staff users only.",
            ),
            401: OpenApiResponse(
                response=StandardErrorResponseSerializer,
                description="Invalid credentials.",
            ),
        }
    )
    def post(self, request, *args, **kwargs):
        """
        EN: Handles JWT token generation for a staff user.
        FA: تولید توکن JWT برای یک کاربر staff را مدیریت می‌کند.
        """
        serializer = self.get_serializer(data=request.data)
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as e:
            raise InvalidToken(e.args[0])

        user = serializer.user
        if not user or not user.is_staff:
            raise PermissionDenied("Administrative login is restricted to staff members only.")

        return Response(serializer.validated_data, status=status.HTTP_200_OK)


class UserViewSet(viewsets.ModelViewSet):
    """
    EN:
    ViewSet for managing users, providing CRUD operations with tailored serializers.
    Restricts access based on administrative roles or account ownership.

    FA:
    ViewSet برای مدیریت کاربران، ارائه عملیات CRUD با سریالایزرهای اختصاصی.
    دسترسی را بر اساس نقش‌های مدیریتی یا مالکیت حساب محدود می‌کند.
    """

    queryset = User.objects.all()
    permission_classes = [IsAdminUser]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["username", "email"]

    def get_serializer_class(self):
        """
        EN: Determines which serializer to use based on the action and user context.
        FA: بر اساس اکشن و شرایط کاربر، سریالایزر مناسب را تعیین می‌کند.
        """
        if self.action in ("list", "retrieve"):
            if (
                self.action == "retrieve"
                and self.request.user.is_authenticated
                and self.get_object() == self.request.user
            ):
                return UserSerializer
            return UserReadOnlySerializer
        if self.action == "create":
            return UserCreateSerializer
        return UserSerializer

    def get_permissions(self):
        """
        EN: Returns the appropriate permissions for each action.
        FA: مجوزهای مناسب برای هر اکشن را بازمی‌گرداند.
        """
        if self.action == "create":
            return [AllowAny()]
        if self.action == "list":
            return [IsAdminUser()]
        if self.action in ["retrieve", "update", "partial_update", "destroy"]:
            return [IsOwnerOrAdmin()]
        return super().get_permissions()

    def get_queryset(self):
        """
        EN: Returns a filtered queryset where regular users can only see their own profile.
        FA: یک QuerySet فیلتر شده بازمی‌گرداند که کاربران عادی فقط پروفایل خودشان را ببینند.
        """
        queryset = super().get_queryset()
        user = self.request.user
        if user.is_authenticated and user.is_staff:
            return queryset
        if user.is_authenticated:
            return queryset.filter(pk=user.pk)
        return queryset.none()

    @action(
        detail=False,
        methods=["get"],
        permission_classes=[IsAuthenticated],
        url_path="me",
    )
    def me(self, request):
        """
        EN: Endpoint to retrieve the currently authenticated user's profile.
        FA: اندپوینت برای دریافت پروفایل کاربر فعلی که احراز هویت شده است.
        """
        user = self.get_queryset().get(pk=request.user.pk)
        serializer = UserSerializer(user, context={"request": request})
        return Response(serializer.data)

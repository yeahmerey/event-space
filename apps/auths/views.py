from django.shortcuts import render

from typing import Any
import secrets
from apps.auths.constants import ACCESS_TOKEN_HEADER, REFRESH_TOKEN_HEADER
from rest_framework_simplejwt.views import TokenRefreshView

from django.utils.translation import gettext_lazy as _
from django.db.models import Count, ProtectedError, QuerySet, Q
from django.utils.decorators import method_decorator
from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import (
    AllowAny,
    BasePermission,
    IsAdminUser,
    IsAuthenticated,
)
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.status import (
    HTTP_201_CREATED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
)
from rest_framework.viewsets import GenericViewSet, ModelViewSet
from rest_framework_simplejwt.tokens import RefreshToken

from apps.abstracts.decorators import throttle, validate_serializer_data
from apps.auths.models import Organization, User, UserProfile
from apps.auths.permissions import (
    IsOrganizationOwnerOrReadOnly,
    IsSelfOrAdmin,
)
from apps.auths.serializers import (
    LanguageSerializer,
    LoginSerializer,
    OrganizationListSerializer,
    OrganizationWriteSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetRequestSerializer,
    RegisterSerializer,
    UserProfileReadSerializer,
    UserProfileWriteSerializer,
    UserSerializer,
    UserListSerializer,
)
from apps.auths.tasks import send_password_reset_email, send_welcome_email
from apps.auths.caches import (
    PasswordResetOTPCacheAccessor,
    PreferredLanguageCacheAccessor,
)


class UserViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    GenericViewSet,
):
    queryset = User.objects.order_by("id")
    serializer_class = UserSerializer

    def get_permissions(self) -> list[BasePermission]:
        if self.action in (
            "register",
            "login",
            "password_reset",
            "password_reset_confirm",
        ):
            return [AllowAny()]
        if self.action == "list":
            return [IsAdminUser()]
        if self.action in ("me", "language"):
            return [IsAuthenticated()]
        return [IsSelfOrAdmin()]

    @action(detail=False, methods=["post"])
    @method_decorator(throttle(rate="5/m", key="ip"))
    @validate_serializer_data(RegisterSerializer)
    def register(
        self, request: Request, *args: Any, **kwargs: Any
    ) -> Response:
        serializer: BaseSerializer = kwargs["serializer"]
        user = serializer.save()
        send_welcome_email.delay(user.pk)
        return Response(serializer.data, status=HTTP_201_CREATED)

    @action(detail=False, methods=["post"])
    @method_decorator(throttle(rate="5/m", key="ip"))
    def login(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = serializer.validated_data["user"]
        refresh = RefreshToken.for_user(user)

        return Response(
            data=UserSerializer(user).data,
            headers={
                ACCESS_TOKEN_HEADER: str(refresh.access_token),
                REFRESH_TOKEN_HEADER: str(refresh),
            },
        )

    @action(detail=False, methods=["get", "patch"])
    def me(self, request: Request) -> Response:
        if request.method == "GET":
            return Response(self.get_serializer(request.user).data)
        serializer = self.get_serializer(
            request.user, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)

    @action(detail=False, methods=["patch"])
    def language(self, request: Request) -> Response:
        serializer = LanguageSerializer(request.user, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        PreferredLanguageCacheAccessor.delete(request.user.pk)
        return Response(serializer.data)

    @action(detail=False, methods=["post"], url_path="password-reset")
    @method_decorator(throttle(rate="3/m", key="ip"))
    def password_reset(self, request: Request) -> Response:
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = User.objects.filter(
            email=serializer.validated_data["email"], is_active=True
        ).first()
        if user is not None:
            code = f"{secrets.randbelow(10 ** 6):06d}"
            PasswordResetOTPCacheAccessor.set(user.pk, code)
            send_password_reset_email.delay(user.pk, code)
        return Response({"detail": _("If the account exists, a code was sent.")})

    @action(
        detail=False, methods=["post"], url_path="password-reset/confirm"
    )
    @method_decorator(throttle(rate="5/m", key="ip"))
    def password_reset_confirm(self, request: Request) -> Response:
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = User.objects.filter(
            email=data["email"], is_active=True
        ).first()
        if user is None or not PasswordResetOTPCacheAccessor.check(
            user.pk, data["code"]
        ):
            return Response(
                {"detail": _("Invalid or expired code.")},
                status=HTTP_400_BAD_REQUEST,
            )
        user.set_password(data["new_password"])
        user.save(update_fields=["password"])
        PasswordResetOTPCacheAccessor.delete(user.pk)
        return Response({"detail": _("Password has been changed.")})

    def destroy(
        self, request: Request, *args: Any, **kwargs: Any
    ) -> Response:
        try:
            self.perform_destroy(self.get_object())
        except ProtectedError:
            return Response(
                {"detail": _("User owns related objects.")},
                status=HTTP_400_BAD_REQUEST,
            )
        return Response(status=HTTP_204_NO_CONTENT)

    def get_queryset(self) -> QuerySet[User]:
        queryset = super().get_queryset()

        if self.action != "list":
            return queryset

        search = self.request.query_params.get("search", "").strip()
        is_active = self.request.query_params.get("is_active")

        if search:
            queryset = queryset.filter(
                Q(email__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
            )

        if is_active is not None:
            value = is_active.lower()

            if value in ("true", "1"):
                queryset = queryset.filter(is_active=True)
            elif value in ("false", "0"):
                queryset = queryset.filter(is_active=False)
            else:
                raise ValidationError({
                    "is_active": _("Use true or false.")
                })

        return queryset.annotate(
            events_count=Count("organized_events")
        )


    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.action == "list":
            return UserListSerializer

        return UserSerializer

class UserProfileViewSet(ModelViewSet):
    serializer_class = UserProfileReadSerializer
    permission_classes = [IsAuthenticated]

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.action in (
            "create",
            "update",
            "partial_update",
        ):
            return UserProfileWriteSerializer

        return UserProfileReadSerializer

    def get_queryset(self) -> QuerySet[UserProfile]:
        return (
            UserProfile.objects
            .select_related("user")
            .filter(user=self.request.user)
            .order_by("id")
        )

    def perform_create(self, serializer: BaseSerializer) -> None:
        if self.get_queryset().exists():
            raise ValidationError(
                {"detail": _("Profile already exists.")}
            )

        serializer.save(user=self.request.user)


class OrganizationViewSet(ModelViewSet):
    queryset = Organization.objects.select_related(
        "owner"
    ).order_by("id")

    serializer_class = OrganizationListSerializer
    permission_classes = [IsOrganizationOwnerOrReadOnly]

    def get_serializer_class(self) -> type[BaseSerializer]:
        if self.action in (
            "create",
            "update",
            "partial_update",
        ):
            return OrganizationWriteSerializer

        return OrganizationListSerializer

    def perform_create(self, serializer: BaseSerializer) -> None:
        serializer.save(owner=self.request.user)

    def get_queryset(self) -> QuerySet[Organization]:
        queryset = super().get_queryset()

        if self.action != "list":
            return queryset

        search = self.request.query_params.get("search", "").strip()
        owner = self.request.query_params.get("owner")

        if search:
            queryset = queryset.filter(
                name__icontains=search
            )

        if owner is not None:
            try:
                owner_id = int(owner)

                if not 1 <= owner_id <= 2**63 - 1:
                    raise ValueError

            except ValueError:
                raise ValidationError({
                    "owner": _("Invalid owner ID.")
                })

            queryset = queryset.filter(owner_id=owner_id)

        return queryset


class CustomTokenRefreshView(TokenRefreshView):

    def post(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        response = super().post(request, *args, **kwargs)

        if response.status_code == 200:
            access_token = response.data.pop("access")
            response[ACCESS_TOKEN_HEADER] = access_token

        return response
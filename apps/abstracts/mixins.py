from typing import Any, Type

from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import Serializer
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST, HTTP_401_UNAUTHORIZED
from rest_framework.pagination import BasePagination

from hashlib import sha256

from django.core.cache import cache
from django.db.models import Model
from django.utils.translation import get_language
from rest_framework.serializers import BaseSerializer

class DRFResponseMixin:
    """
    Mixin to provide a standardized response format for DRF views.
    """
    def get_drf_response(
        self, 
        request: DRFRequest,
        data: Any, 
        serializer_class: Type[Serializer],
        many: bool = False,
        status_code: int = HTTP_200_OK,
        paginator: BasePagination | None = None,
    ) -> DRFResponse:
        if paginator:
            page = paginator.paginate_queryset(data, request, view=self)
            serializer = serializer_class(
                page,
                many=True, 
                context={'request': request},
            )
            return paginator.get_paginated_response(serializer.data)
        serializer = serializer_class(
            data,
            many=many,
            context={'request': request}
        )
        return DRFResponse(
            data=serializer.data, 
            status=status_code, 
        )

class CacheListMixin:
    CACHE_KEY_PREFIX = ""
    CACHE_TIMEOUT = 300

    def get_cache_key(self) -> str:
        user = self.request.user

        user_type = (
            f"user:{user.pk}:{user.is_staff}"
            if user.is_authenticated
            else "anonymous"
        )

        key_data = (
            f"{user_type}:"
            f"{get_language()}:"
            f"{self.request.build_absolute_uri()}"
        )

        key_hash = sha256(key_data.encode()).hexdigest()

        return f"{self.CACHE_KEY_PREFIX}:{key_hash}"

    def invalidate_list_cache(self) -> None:
        cache.delete_pattern(f"{self.CACHE_KEY_PREFIX}:*")

    def list(
        self,
        request: DRFRequest,
        *args: Any,
        **kwargs: Any,
    ) -> DRFResponse:
        cache_key = self.get_cache_key()
        cached_data = cache.get(cache_key)

        if cached_data is not None:
            return DRFResponse(cached_data)

        response = super().list(request, *args, **kwargs)

        if response.status_code == HTTP_200_OK:
            cache.set(
                cache_key,
                response.data,
                timeout=self.CACHE_TIMEOUT,
            )

        return response

    def perform_create(self, serializer: BaseSerializer) -> None:
        super().perform_create(serializer)
        self.invalidate_list_cache()

    def perform_update(self, serializer: BaseSerializer) -> None:
        super().perform_update(serializer)
        self.invalidate_list_cache()

    def perform_destroy(self, instance: Model) -> None:
        super().perform_destroy(instance)
        self.invalidate_list_cache()
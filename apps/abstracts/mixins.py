from typing import Any, Type

from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import Serializer
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST, HTTP_401_UNAUTHORIZED
from rest_framework.pagination import BasePagination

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
from functools import wraps
from typing import Any, Callable

from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.status import (
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
)


def find_queryset_object_by_query_pk(queryset, entity_name: str):
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(self, request: DRFRequest, *args: Any, **kwargs: Any):
            pk = kwargs.get("pk", "")

            if not str(pk).isdigit():
                return DRFResponse(
                    data={"details": [f"{entity_name} ID must be a number."]},
                    status=HTTP_400_BAD_REQUEST,
                )

            try:
                kwargs["object"] = queryset.get(pk=pk)
            except queryset.model.DoesNotExist:
                return DRFResponse(
                    data={
                        "details": [
                            f"{entity_name} with ID {pk} hasn't been found."
                        ]
                    },
                    status=HTTP_404_NOT_FOUND,
                )

            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator


def validate_serializer_data(serializer_class, many: bool = False):
    def decorator(func: Callable):
        @wraps(func)
        def wrapper(self, request: DRFRequest, *args: Any, **kwargs: Any):
            if request.method in ("POST", "PUT", "PATCH"):
                data = request.data
            else:
                data = request.query_params

            instance = kwargs.get("object")

            serializer = serializer_class(
                instance=instance,
                data=data,
                partial=request.method == "PATCH",
                many=many,
                context={"request": request},
            )

            if not serializer.is_valid():
                return DRFResponse(
                    data=serializer.errors,
                    status=HTTP_400_BAD_REQUEST,
                )

            kwargs["serializer"] = serializer
            kwargs["validated_data"] = dict(serializer.validated_data)

            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator
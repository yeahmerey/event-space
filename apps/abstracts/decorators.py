from functools import wraps
from typing import Any, Callable

from django.db.models import QuerySet
from django.http import HttpRequest, JsonResponse
from django.utils.translation import gettext as _
from django_ratelimit.decorators import ratelimit
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse
from rest_framework.serializers import BaseSerializer
from rest_framework.status import (
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
)


ViewCallable = Callable[..., DRFResponse]
ViewDecorator = Callable[[ViewCallable], ViewCallable]

ThrottleCallable = Callable[..., DRFResponse | JsonResponse]
ThrottleDecorator = Callable[[ViewCallable], ThrottleCallable]


def find_queryset_object_by_query_pk(
    queryset: QuerySet,
    entity_name: str,
) -> ViewDecorator:
    def decorator(func: ViewCallable) -> ViewCallable:
        @wraps(func)
        def wrapper(
            self,
            request: DRFRequest,
            *args: Any,
            **kwargs: Any,
        ) -> DRFResponse:
            pk = kwargs.get("pk", "")

            if not str(pk).isdigit():
                return DRFResponse(
                    data={
                        "details": [
                            _("%(entity)s ID must be a number.")
                            % {"entity": entity_name}
                        ]
                    },
                    status=HTTP_400_BAD_REQUEST,
                )

            try:
                kwargs["object"] = queryset.get(pk=pk)
            except queryset.model.DoesNotExist:
                return DRFResponse(
                    data={
                        "details": [
                            _(
                                "%(entity)s with ID %(pk)s "
                                "hasn't been found."
                            )
                            % {
                                "entity": entity_name,
                                "pk": pk,
                            }
                        ]
                    },
                    status=HTTP_404_NOT_FOUND,
                )

            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator


def validate_serializer_data(
    serializer_class: type[BaseSerializer],
    many: bool = False,
) -> ViewDecorator:
    def decorator(func: ViewCallable) -> ViewCallable:
        @wraps(func)
        def wrapper(
            self,
            request: DRFRequest,
            *args: Any,
            **kwargs: Any,
        ) -> DRFResponse:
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
            kwargs["validated_data"] = dict(
                serializer.validated_data
            )

            return func(self, request, *args, **kwargs)

        return wrapper

    return decorator


def throttle(rate: str, key: str) -> ThrottleDecorator:
    """
    Limit the number of requests using django-ratelimit.

    Supported keys: user, ip, user_or_ip.
    Supported rates: N/m, N/s.
    """
    allowed_keys = {"user", "ip", "user_or_ip"}

    if key not in allowed_keys:
        raise ValueError(
            _("Unsupported throttle key: %(key)s") % {"key": key}
        )

    retry_after = "60" if rate.endswith("/m") else "1"

    def decorator(func: ViewCallable) -> ThrottleCallable:
        group = f"{func.__module__}.{func.__qualname__}"

        @wraps(func)
        @ratelimit(
            group=group,
            key=key,
            rate=rate,
            method=ratelimit.ALL,
            block=False,
        )
        def wrapper(
            request: HttpRequest | DRFRequest,
            *args: Any,
            **kwargs: Any,
        ) -> DRFResponse | JsonResponse:
            if getattr(request, "limited", False):
                response = JsonResponse(
                    {"detail": _("Request limit exceeded.")},
                    status=429,
                )
                response["Retry-After"] = retry_after
                return response

            return func(request, *args, **kwargs)

        return wrapper

    return decorator

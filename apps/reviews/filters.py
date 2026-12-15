from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request


MAX_DIGITS = 18


def get_number_param(request: Request, name: str) -> int | None:
    value = request.query_params.get(name)
    if not value:
        return None
    if not value.isdecimal() or len(value) > MAX_DIGITS:
        raise ValidationError(
            {
                name: [
                    _("Query parameter '%(name)s' must be a number.")
                    % {"name": name}
                ]
            }
        )
    return int(value)

from django.db import models
from django.core.validators import MinValueValidator
from django.utils.translation import gettext_lazy as _


class Venue(models.Model):
    """
    Represents a physical location where events can be held.
    Each venue has a name, address, city, capacity, and an active status
    indicating whether it is currently available for use.
    """
    name = models.CharField(_("Name"), max_length=150)
    address = models.CharField(_("Address"), max_length=255)
    city = models.CharField(_("City"), max_length=100)

    capacity = models.PositiveIntegerField(
        _("Capacity"),
        validators=[MinValueValidator(1)],
    )

    is_active = models.BooleanField(_("Is active"), default=True)
    created_at = models.DateTimeField(_("Created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("Venue")
        verbose_name_plural = _("Venues")

        ordering = ["city", "name"]

        constraints = [
            models.UniqueConstraint(
                fields=["name", "address", "city"],
                name="unique_venue_location",
            ),
        ]

    def __str__(self) -> str:
        """
        Return the venue's name and city as a string representation
        of the object.
        """
        return f"{self.name}, {self.city}"

from django.db import models
from django.core.validators import MinValueValidator


class Venue(models.Model):
    """
    Represents a physical location where events can be held. 
    Each venue has a name, address, city, capacity, and an active status indicating whether it is currently available for use.    
    """
    name = models.CharField(max_length=150,)
    address = models.CharField(max_length=255,)
    city = models.CharField(max_length=100,)
    
    capacity = models.PositiveIntegerField(
        validators=[MinValueValidator(1)], 
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta :
        #Display venues alphabetically by city and then by name in ascending order.
        ordering = ["city", "name"]
        #Prevent duplicate venues at the same location.
        constraints = [
            models.UniqueConstraint(
                fields=["name", "address", "city"],
                name="unique_venue_location",
            ),
        ]

    def __str__(self) -> str:
        """Return the venue's name and city as a string representation of the object."""
        return f"{self.name}, {self.city}"


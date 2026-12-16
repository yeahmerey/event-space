from typing import Any

from django.db import models
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _


class Category(models.Model):
    """Class model for Category"""
    name = models.CharField(
        _("Name"),
        max_length=100,
        unique=True,
    )
    slug = models.SlugField(
        _("Slug"),
        max_length=120,
        unique=True,
        blank=True
    )
    description = models.TextField(
        _("Description"),
        blank=True
    )

    class Meta:
        verbose_name = _("Category")
        verbose_name_plural = _("Categories")

    def save(self, *args: Any, **kwargs: Any) -> None:
        """
        Generation of a automatic slug based on the name of the category
        if it is not provided.
        'Information Technology' -> 'information-technnology'
        """
        if not self.slug:
            self.slug = slugify(self.name)

        super().save(*args, **kwargs)

    def __str__(self) -> str:
        """
        Returns the name of the category as a string representation
        of the object.
        """
        return self.name

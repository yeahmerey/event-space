from typing import Any

from django.db import models
from django.utils.text import slugify


class Category(models.Model): 
    """Class model for Category"""
    name = models.CharField(
        max_length=100,
        unique=True,
    )
    slug = models.SlugField(
        max_length=120,
        unique=True,
        blank=True
    )
    description= models.TextField(blank=True)

    class Meta: 
        verbose_name = "Category"
        verbose_name_plural = "Categories"

    def save(self, *args: Any, **kwargs: Any) -> None:
        """
        Generation of a automatic slug based on the name of the category if it is not provided.
        'Information Technology' -> 'information-technnology'
        """
        if not self.slug: 
            self.slug = slugify(self.name)

        super().save(*args, **kwargs)

    def __str__(self) -> str:
        """
        Returns the name of the category as a string representation of the object.
        """
        return self.name

    
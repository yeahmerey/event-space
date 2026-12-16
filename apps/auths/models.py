from django.db import models

from django.core.exceptions import ValidationError
from typing import Any
from django.conf import settings
from django.utils.translation import gettext_lazy as _

from django.contrib.auth.models import (
    AbstractBaseUser,
    PermissionsMixin,
    BaseUserManager,
)

from django.db.models import (
    EmailField,
    CharField,
    BooleanField,
    ForeignKey,
    OneToOneField
)


class UserManager(BaseUserManager):
    def __obtain_user_instance(
            self,
            email: str,
            password: str,
            **kwargs: dict[str, Any],
    ) -> 'User':
        if not email:
            raise ValidationError(
                message=_('Email field is required'),
                code='email_empty'
            )

        new_user: 'User' = self.model(
            email=self.normalize_email(email),
            password=password,
            **kwargs,
        )
        return new_user

    def create_user(
        self,
        email: str,
        first_name: str,
        last_name: str,
        password: str,
        **kwargs: dict[str, Any],
    ) -> 'User':

        new_user: 'User' = self.__obtain_user_instance(
            email=email,
            first_name=first_name,
            last_name=last_name,
            password=password,
            **kwargs,
        )
        new_user.set_password(password)
        new_user.save(using=self._db)
        return new_user

    def create_superuser(
        self,
        email: str,
        password: str,
        **kwargs: dict[str, Any],
    ) -> 'User':
        """Create super user. Used by manage.py createsuperuser."""
        new_user: 'User' = self.__obtain_user_instance(
            email=email,
            password=password,
            is_staff=True,
            is_superuser=True,
            **kwargs,
        )
        new_user.set_password(password)
        new_user.save(using=self._db)
        return new_user


class User(AbstractBaseUser, PermissionsMixin):
    email = EmailField(_("email"), max_length=150, unique=True, db_index=True)
    first_name = CharField(_("first name"), max_length=50)
    last_name = CharField(_("last name"), max_length=50)
    is_active = BooleanField(_("active"), default=True)
    is_staff = BooleanField(_("staff status"), default=False)
    preferred_language = CharField(
        _("preferred language"),
        max_length=2,
        choices=settings.LANGUAGES,
        default="en",
    )

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["first_name", "last_name"]

    class Meta:
        verbose_name = _("user")
        verbose_name_plural = _("users")

    def __str__(self) -> str:
        return self.email


class UserProfile(models.Model):
    user = OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="profile",
        verbose_name=_("user"),
    )
    bio = CharField(_("bio"), max_length=500)
    phone = CharField(_("phone"), max_length=15)
    avatar_url = CharField(_("avatar URL"), max_length=500)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)
    updated_at = models.DateTimeField(_("updated at"), auto_now=True)

    class Meta:
        verbose_name = _("user profile")
        verbose_name_plural = _("user profiles")
        ordering = ("-created_at", "id")

    def __str__(self) -> str:
        return self.user.email


class Organization(models.Model):
    name = CharField(_("name"), max_length=50, unique=True)
    description = CharField(_("description"), max_length=500)
    owner = ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="owned_organizations",
        verbose_name=_("owner"),
    )
    contact_email = EmailField(_("contact email"), max_length=50)
    website = CharField(_("website"), max_length=200)
    created_at = models.DateTimeField(_("created at"), auto_now_add=True)

    class Meta:
        verbose_name = _("organization")
        verbose_name_plural = _("organizations")
        ordering = ("name", )

    def __str__(self) -> str:
        return self.name

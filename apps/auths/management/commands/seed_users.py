from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.auths.models import Organization, User, UserProfile


class Command(BaseCommand):
    help = "Seed users, profiles and organizations."

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        users_data = [
            ("Azamat", "Ilyas", "kk"),
            ("Merey", "Amir", "ru"),
            ("Ylgar", "Ali", "en"),
            ("Akzhol", "Sultan", "kk"),
            ("Yerasyl", "Arman", "ru"),
        ]

        for index, (first_name, last_name, language) in enumerate(
            users_data, start=1
        ):
            email = f"user{index}@example.com"

            user, _ = User.objects.get_or_create(
                email=email,
                defaults={
                    "first_name": first_name,
                    "last_name": last_name,
                    "preferred_language": language,
                    "password": make_password(None),
                },
            )

            UserProfile.objects.get_or_create(
                user=user,
                defaults={
                    "bio": f"Event organizer {index}",
                    "phone": f"+7700000000{index}",
                    "avatar_url": (
                        f"https://example.com/avatar{index}.png"
                    ),
                },
            )

            Organization.objects.get_or_create(
                name=f"Organization {index}",
                defaults={
                    "owner": user,
                    "description": f"Event organization {index}",
                    "contact_email": f"org{index}@example.com",
                    "website": f"https://org{index}.example.com",
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                "Users, profiles and organizations seeded successfully."
            )
        )

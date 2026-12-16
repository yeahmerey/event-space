from django.core.management.base import BaseCommand
from django.db import transaction

from apps.categories.models import Category

CATEGORY_NAMES = [
    "Technology", 
    "Music", 
    "Sport", 
    "Education", 
    "Business", 
    "Art", 
    "Science", 
    "Gaming", 
    "Health", 
    "Culture", 
]

class Command(BaseCommand): 
    help = "Seed the database with categories."

    def add_arguments(self, parser) -> None:
        parser.add_argument(
            "--count", 
            type=int, 
            default=10,
        )
    @transaction.atomic
    def handle(self, *args, **options) -> None:
        count = options["count"]
        created_count = 0 

        for name in CATEGORY_NAMES[:count]:
            _, created = Category.objects.get_or_create(
                name=name
            )
            if created: 
                created_count +=1

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {created_count} categories."
            )
        )
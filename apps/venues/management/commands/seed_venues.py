from django.core.management.base import BaseCommand
from django.db import transaction

from apps.venues.models import Venue

CITIES = ["Almaty", "Astana", "Shymkent"]


class Command(BaseCommand): 
    help = "Seed the database with venues."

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

        for i in range(count):
            _, created = Venue.objects.get_or_create(
                name=f"Event Hall {i+1}", 
                address=f"Central Street {i+1}", 
                city=CITIES[i % len(CITIES)], 
                defaults={
                    "capacity": 100 + i * 50,
                    "is_active": i % 4 != 0, 
                },
            )

            if created: 
                created_count +=1

        self.stdout.write(
            self.style.SUCCESS(
                f"created {created_count} venues."
            )
        )


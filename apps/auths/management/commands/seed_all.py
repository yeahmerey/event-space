from typing import Any

from django.core.management import call_command, get_commands
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction


SEED_COMMANDS = (
    "seed_users",
    "seed_categories",
    "seed_venues",
    "seed_events",
    "seed_registrations",
    "seed_reviews",
)


class Command(BaseCommand):
    help = "Seed all applications in dependency order."

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        available_commands = get_commands()

        missing_commands = [
            command
            for command in SEED_COMMANDS
            if command not in available_commands
        ]

        if missing_commands:
            raise CommandError(
                "Missing seed commands: "
                + ", ".join(missing_commands)
            )

        for command in SEED_COMMANDS:
            self.stdout.write(
                self.style.NOTICE(f"Running {command}...")
            )

            call_command(command, stdout=self.stdout)

        self.stdout.write(
            self.style.SUCCESS(
                "All applications seeded successfully."
            )
        )

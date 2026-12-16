import random
from typing import Any

from django.contrib.auth import get_user_model
from django.core.management.base import (
    BaseCommand,
    CommandError,
    CommandParser,
)
from django.db import transaction
from django.db.models import Count, Q

from apps.events.models import Event
from apps.registrations.models import Registration, Ticket

DEFAULT_COUNT = 200
CANCELLED_RATIO = 0.15
MAX_ATTEMPTS_PER_REGISTRATION = 20
SEED_EVENT_STATUSES = (Event.Status.PUBLISHED, Event.Status.COMPLETED)


class Command(BaseCommand):
    help = "Create registrations (and their tickets) for existing events."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--count",
            type=int,
            default=DEFAULT_COUNT,
            help="How many registrations to create.",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        count = options["count"]
        if count < 0:
            raise CommandError("--count must be 0 or more.")

        user_ids = list(get_user_model().objects.values_list("id", flat=True))
        if not user_ids:
            raise CommandError("No users. Run seed_users first.")

        events = list(
            Event.objects.filter(status__in=SEED_EVENT_STATUSES).annotate(
                taken_seats=Count(
                    "registrations",
                    filter=~Q(
                        registrations__status=Registration.Status.CANCELLED
                    ),
                )
            )
        )
        if not events:
            raise CommandError(
                "No published or completed events. Run seed_events first."
            )

        with transaction.atomic():
            created = self._create_registrations(count, user_ids, events)
            self._sync_ticket_statuses(created)

        self.stdout.write(
            self.style.SUCCESS(f"Created {len(created)} registrations.")
        )
        if len(created) < count:
            self.stdout.write(
                self.style.WARNING(
                    "Not enough free seats or new user/event pairs "
                    f"for {count - len(created)} more."
                )
            )

    def _create_registrations(
        self, count: int, user_ids: list[int], events: list[Event]
    ) -> list[Registration]:
        taken_pairs = set(
            Registration.objects.values_list("user_id", "event_id")
        )
        created: list[Registration] = []
        attempts = count * MAX_ATTEMPTS_PER_REGISTRATION

        while len(created) < count and attempts > 0:
            attempts -= 1
            event = random.choice(events)
            user_id = random.choice(user_ids)
            if (user_id, event.id) in taken_pairs:
                continue
            if event.taken_seats >= event.capacity:
                continue

            status = self._pick_status(event)
            if status != Registration.Status.CANCELLED:
                event.taken_seats += 1

            created.append(
                Registration.objects.create(
                    user_id=user_id, event=event, status=status
                )
            )
            taken_pairs.add((user_id, event.id))

        return created

    def _pick_status(self, event: Event) -> str:
        if random.random() < CANCELLED_RATIO:
            return Registration.Status.CANCELLED
        if event.status == Event.Status.COMPLETED:
            return Registration.Status.ATTENDED
        return Registration.Status.ACTIVE

    def _sync_ticket_statuses(self, created: list[Registration]) -> None:
        """Ticket status must match the registration status."""
        tickets = Ticket.objects.filter(registration__in=created)
        tickets.filter(
            registration__status=Registration.Status.CANCELLED
        ).update(status=Ticket.Status.VOID)
        tickets.filter(
            registration__status=Registration.Status.ATTENDED
        ).update(status=Ticket.Status.USED)

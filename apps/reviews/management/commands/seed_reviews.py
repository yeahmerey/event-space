from typing import Any

from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction
from django.db.models import Exists, OuterRef

from apps.events.models import Event
from apps.registrations.models import Registration
from apps.reviews.models import Review, ReviewReply

DEFAULT_COUNT = 20

REVIEWS = (
    (5, "Great event, everything was well organized!"),
    (4, "Interesting speakers, but the hall was a bit crowded."),
    (3, "Not bad, but I expected more practice."),
    (5, "I learned a lot and met new people."),
    (2, "The event started late and the sound was poor."),
)
REPLIES = (
    "Thank you for coming! See you at the next event.",
    "Thanks for the feedback, we will improve it next time.",
)


class Command(BaseCommand):
    help = "Create demo reviews and replies for completed events."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "--count",
            type=int,
            default=DEFAULT_COUNT,
            help="Maximum number of reviews to create.",
        )

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        existing_review = Review.objects.filter(
            user_id=OuterRef("user_id"),
            event_id=OuterRef("event_id"),
        )
        registrations = (
            Registration.objects.select_related("user", "event__organizer")
            .filter(
                status=Registration.Status.ATTENDED,
                event__status=Event.Status.COMPLETED,
            )
            .exclude(Exists(existing_review))
            .order_by("pk")[:max(options["count"], 0)]
        )

        reviews_count = 0
        replies_count = 0
        for index, registration in enumerate(registrations):
            rating, comment = REVIEWS[index % len(REVIEWS)]
            review = Review.objects.create(
                user=registration.user,
                event=registration.event,
                rating=rating,
                comment=comment,
            )
            reviews_count += 1

            # The organizer replies to every second review.
            if index % 2 == 0:
                ReviewReply.objects.create(
                    review=review,
                    author=registration.event.organizer,
                    content=REPLIES[replies_count % len(REPLIES)],
                )
                replies_count += 1

        if reviews_count == 0:
            self.stdout.write(
                self.style.WARNING(
                    "Nothing to create: no attended registrations of "
                    "completed events without a review."
                )
            )
            return

        self.stdout.write(
            self.style.SUCCESS(
                f"Created {reviews_count} reviews and {replies_count} replies."
            )
        )

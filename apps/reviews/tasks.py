from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.db.models import Exists, OuterRef
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from apps.auths.models import User
from apps.events.models import Event
from apps.registrations.models import Registration
from apps.reviews.models import Review, ReviewReply

REVIEW_REMINDER_DAYS_AGO = 1


def user_language(user: User) -> str:
    """Return the language in which the user wants to get emails."""
    return getattr(user, "preferred_language", "") or settings.LANGUAGE_CODE


@shared_task
def notify_organizer_new_review(review_id: int) -> str:
    """Tell the event organizer about a new review."""
    review = (
        Review.objects.select_related("event__organizer", "user")
        .filter(pk=review_id)
        .first()
    )
    if review is None:
        return f"Review {review_id} not found"

    organizer = review.event.organizer
    data = {
        "user": review.user.email,
        "rating": review.rating,
        "event": review.event.title,
        "comment": review.comment,
    }
    with translation.override(user_language(organizer)):
        subject = _('New review for "%(event)s"') % data
        message = _(
            '%(user)s left a %(rating)s/5 review for "%(event)s":\n\n'
            "%(comment)s"
        ) % data

    send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[organizer.email],
    )
    return f"Notified organizer about review {review_id}"


@shared_task
def notify_author_new_reply(reply_id: int) -> str:
    """Tell the review author that the organizer replied."""
    reply = (
        ReviewReply.objects.select_related("review__user", "review__event")
        .filter(pk=reply_id)
        .first()
    )
    if reply is None:
        return f"Reply {reply_id} not found"

    author = reply.review.user
    data = {"event": reply.review.event.title, "content": reply.content}
    with translation.override(user_language(author)):
        subject = _('Organizer replied to your review of "%(event)s"') % data
        message = _("Reply:\n\n%(content)s") % data

    send_mail(
        subject=subject,
        message=message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[author.email],
    )
    return f"Notified author about reply {reply_id}"


@shared_task
def ask_for_reviews_for_yesterdays_events() -> str:
    """Ask guests of yesterday's events who left no review to write one."""
    yesterday = timezone.localdate() - timedelta(days=REVIEW_REMINDER_DAYS_AGO)
    existing_review = Review.objects.filter(
        user_id=OuterRef("user_id"),
        event_id=OuterRef("event_id"),
    )
    attended = (
        Registration.objects.select_related("user", "event")
        .filter(
            status=Registration.Status.ATTENDED,
            event__status=Event.Status.COMPLETED,
            event__starts_at__date=yesterday,
        )
        .exclude(Exists(existing_review))
    )

    sent = 0
    for registration in attended:
        data = {"event": registration.event.title}
        with translation.override(user_language(registration.user)):
            subject = _('How was "%(event)s"?') % data
            message = _(
                'You attended "%(event)s" yesterday. '
                "Leave a review to help other guests."
            ) % data

        send_mail(
            subject=subject,
            message=message,
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[registration.user.email],
        )
        sent += 1

    return f"Asked {sent} attendees to review yesterday's events"

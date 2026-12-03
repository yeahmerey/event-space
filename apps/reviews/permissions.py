from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView
from apps.reviews.models import Review, ReviewReply

class IsReviewAuthorOrReadOnly(BasePermission):
    """
    Короче что я сейчас делаю: читать отзыв может любой, а вот менять удалять может только автор
    """

    def has_permission(self, request: Request, view: APIView) -> bool:
        if request.method in SAFE_METHODS:
           return True
        return bool(request.user and request.user.is_authenticated)
 
    def has_object_permission(
        self, request: Request, view: APIView, obj: Review
    ) -> bool:
        if request.method in SAFE_METHODS:
           return True
        return obj.user_id == request.user.id
    
class IsEventOrganizerForReply(BasePermission):
    """А тут: отвечать на отзыв может только организатор события"""
    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(request.user and request.user.is_authenticated)
    def has_object_permission(self,request: Request, view: APIView, obj: ReviewReply) -> bool:
        return obj.review.event.organizer_id == request.user.id
    
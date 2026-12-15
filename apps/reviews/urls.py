from rest_framework.routers import DefaultRouter

from apps.reviews.views import ReviewReplyViewSet, ReviewViewSet

router = DefaultRouter()
router.register("replies", ReviewReplyViewSet, basename="review-replies")
router.register("", ReviewViewSet, basename="reviews")

urlpatterns = router.urls

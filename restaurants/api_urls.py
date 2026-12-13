from rest_framework.routers import SimpleRouter

from .api_views import RestaurantViewSet

router = SimpleRouter()
router.register("restaurants", RestaurantViewSet, basename="api-restaurant")

urlpatterns = router.urls

from rest_framework.routers import SimpleRouter

from .api_views import InventoryViewSet

router = SimpleRouter()
router.register("inventory", InventoryViewSet, basename="api-inventory")

urlpatterns = router.urls

from .models import Restaurant


def owner_restaurant(user):
    """Return the restaurant owned by `user`, or None."""
    if not user.is_authenticated:
        return None
    return Restaurant.objects.filter(owner=user).first()

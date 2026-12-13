"""Role based permission classes for the REST API."""
from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsRole(BasePermission):
    roles = ()

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.role in self.roles)


class IsCustomer(IsRole):
    roles = ("customer",)


class IsOwner(IsRole):
    roles = ("owner",)


class IsAdminRole(IsRole):
    roles = ("admin",)


class IsOwnerOrAdmin(IsRole):
    roles = ("owner", "admin")


class ReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS

from rest_framework.permissions import BasePermission

from .models import OrganizationRole
from .utils import get_active_membership


class BaseOrganizationPermission(BasePermission):
    allowed_roles = None

    def _get_org_id(self, view):
        kwarg = getattr(view, "organization_lookup_kwarg", "organization_id")
        return view.kwargs.get(kwarg)

    def _get_membership(self, request, org_id):
        cache = getattr(request, "_org_membership_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            request._org_membership_cache = cache
        if org_id not in cache:
            cache[org_id] = get_active_membership(org_id, request.user)
        return cache[org_id]

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        org_id = self._get_org_id(view)
        if org_id is None:
            return False
        membership = self._get_membership(request, org_id)
        if membership is None:
            return False
        return self.allowed_roles is None or membership.role in self.allowed_roles


class IsActiveMember(BaseOrganizationPermission):
    pass


class IsAdminOrOwner(BaseOrganizationPermission):
    allowed_roles = (OrganizationRole.OWNER, OrganizationRole.ADMIN)


class IsOwner(BaseOrganizationPermission):
    allowed_roles = (OrganizationRole.OWNER,)

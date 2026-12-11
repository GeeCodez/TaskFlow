from rest_framework import generics, permissions

from .models import Organization
from .permissions import IsActiveMember, IsAdminOrOwner, IsOwner
from .serializers import OrganizationSerializer
from .services.organization_services import (
    create_organization,
    deactivate_organization,
    update_organization,
)
from .utils import get_active_org_queryset


class OrganizationListCreateView(generics.ListCreateAPIView):
    """
    GET  lists every active organization the user belongs to. POST creates a new organization with the user as the owner.
    """
    permission_classes = [permissions.IsAuthenticated]
    serializer_class = OrganizationSerializer

    def get_queryset(self):
        return get_active_org_queryset(self.request.user).select_related("created_by")

    def perform_create(self, serializer):
        serializer.instance = create_organization(
            name=serializer.validated_data["name"],
            description=serializer.validated_data.get("description", ""),
            creator=self.request.user,
        )


class OrganizationDetailView(generics.RetrieveUpdateDestroyAPIView):
    """
    GET    any active member
    PATCH  owner or admin
    DELETE owner only (soft-deactivates the organization)
    """
    queryset = Organization.objects.filter(is_active=True)
    serializer_class = OrganizationSerializer
    lookup_url_kwarg = "organization_id"
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [permissions.IsAuthenticated(), IsAdminOrOwner()]

        if self.request.method == "DELETE":
            return [permissions.IsAuthenticated(), IsOwner()]

        return [permissions.IsAuthenticated(), IsActiveMember()]

    def perform_update(self, serializer):
        serializer.instance = update_organization(
            organization=serializer.instance,
            name=serializer.validated_data.get("name"),
            description=serializer.validated_data.get("description"),
        )

    def perform_destroy(self, instance):
        deactivate_organization(organization=instance)


# ---------------------------------------------------------------------------
# Phase 6 — membership views
# ---------------------------------------------------------------------------

# MemberListAddView       GET/POST  /organizations/{id}/members/
# MemberDetailView        GET       /organizations/{id}/members/{membership_id}/
# MemberRoleUpdateView    PATCH     /organizations/{id}/members/{membership_id}/
# MemberRemoveView        DELETE    /organizations/{id}/members/{membership_id}/
# LeaveOrganizationView   POST      /organizations/{id}/leave/
# TransferOwnershipView   POST      /organizations/{id}/transfer-ownership/

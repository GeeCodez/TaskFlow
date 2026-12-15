from django.contrib.auth import get_user_model
from rest_framework import generics, permissions, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Organization, OrganizationMembership
from .permissions import IsActiveMember, IsAdminOrOwner, IsOwner
from .serializers import (
    AddMemberSerializer,
    OrganizationMembershipAdminSerializer,
    OrganizationMembershipSerializer,
    OrganizationSerializer,
)
from .services.organization_services import (
    add_organization_member,
    change_member_role,
    create_organization,
    deactivate_organization,
    leave_organization,
    remove_organization_member,
    transfer_organization_ownership,
    update_organization,
)
from .utils import get_active_members_queryset, get_active_membership, get_active_org_queryset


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
            name=serializer.validated_data.get("name", serializer.instance.name),
            description=serializer.validated_data.get("description", serializer.instance.description),
        )

    def perform_destroy(self, instance):
        deactivate_organization(organization=instance)


# Membership views — list/add, detail/update/remove, leave, transfer

class _MembershipViewMixin:
    """Shared queryset and serializer selection for membership views."""

    def _get_organization(self):
        return generics.get_object_or_404(
            Organization,
            pk=self.kwargs["organization_id"],
            is_active=True,
        )

    def _viewer_is_admin(self, organization):
        membership = get_active_membership(organization, self.request.user)
        return membership is not None and membership.role in (
            "OWNER", "ADMIN"
        )

    def get_membership_serializer_class(self, organization):
        if self._viewer_is_admin(organization):
            return OrganizationMembershipAdminSerializer
        return OrganizationMembershipSerializer


class MemberListAddView(_MembershipViewMixin, generics.ListCreateAPIView):
    """
    GET  any active member — returns the member directory.
    POST owner or admin — adds a new member.
    """

    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAuthenticated(), IsAdminOrOwner()]
        return [permissions.IsAuthenticated(), IsActiveMember()]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AddMemberSerializer
        org = self._get_organization()
        # membership serializer class shows different results for membership based on whether the viewer is an admin or not.
        return self.get_membership_serializer_class(org)

    def get_queryset(self):
        return get_active_members_queryset(self._get_organization()).select_related("user")

    def perform_create(self, serializer):
        org = self._get_organization()
        try:
            membership = add_organization_member(
                organization=org,
                user=serializer.validated_data["user_id"],
                role=serializer.validated_data["role"],
            )
        except ValueError as exc:
            raise ValidationError(str(exc))
        serializer.instance = membership


class MemberDetailView(_MembershipViewMixin, generics.RetrieveUpdateDestroyAPIView):
    """
    GET    any active member
    PATCH  owner or admin (role change)
    DELETE owner or admin (remove member)
    """
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_permissions(self):
        if self.request.method in ("PATCH", "DELETE"):
            return [permissions.IsAuthenticated(), IsAdminOrOwner()]
        return [permissions.IsAuthenticated(), IsActiveMember()]

    def get_serializer_class(self):
        org = self._get_organization()
        return self.get_membership_serializer_class(org)

    lookup_url_kwarg = "membership_id"

    def get_queryset(self):
        return OrganizationMembership.objects.filter(
            organization=self._get_organization(),
            is_active=True,
        ).select_related("user")

    def perform_update(self, serializer):
        new_role = serializer.validated_data.get("role", serializer.instance.role)
        if new_role is None:
            raise ValidationError({"role": "This field is required."})
        org = self._get_organization()
        try:
            serializer.instance = change_member_role(
                organization=org,
                actor=self.request.user,
                target_membership=serializer.instance,
                new_role=new_role,
            )
        except ValueError as exc:
            raise ValidationError(str(exc))

    def perform_destroy(self, instance):
        org = self._get_organization()
        try:
            remove_organization_member(
                organization=org,
                actor=self.request.user,
                target_membership=instance,
            )
        except ValueError as exc:
            raise PermissionDenied(str(exc))


class LeaveOrganizationView(_MembershipViewMixin, APIView):
    """POST — authenticated user leaves the organization."""
    permission_classes = [permissions.IsAuthenticated, IsActiveMember]

    def post(self, request, organization_id):
        org = self._get_organization()
        try:
            leave_organization(organization=org, user=request.user)
        except ValueError as exc:
            raise ValidationError(str(exc))
        return Response(status=status.HTTP_204_NO_CONTENT)


class TransferOwnershipView(_MembershipViewMixin, APIView):
    """POST — owner transfers ownership to an existing active member."""
    permission_classes = [permissions.IsAuthenticated, IsOwner]

    def post(self, request, organization_id):
        org = self._get_organization()
        new_owner_id = request.data.get("user_id")
        if not new_owner_id:
            raise ValidationError({"user_id": "This field is required."})
        new_owner = generics.get_object_or_404(
            get_user_model(), pk=new_owner_id, is_active=True
        )
        try:
            transfer_organization_ownership(
                organization=org,
                current_owner=request.user,
                new_owner_user=new_owner,
            )
        except ValueError as exc:
            raise ValidationError(str(exc))
        return Response(status=status.HTTP_200_OK)

from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied

from .models import OrganizationMembership
from .permissions import IsOrganizationAdminOrOwner, IsOrganizationMemberReadOnlyOrAdmin
from .serializers import (
    AddOrganizationMemberSerializer,
    OrganizationCreateSerializer,
    OrganizationSerializer,
)
from .utils import get_organization


class OrganizationViewMixin:
    def get_organization(self):
        return get_organization(self.kwargs["org_pk"])


class OrganizationCreateView(generics.CreateAPIView):
    serializer_class = OrganizationCreateSerializer


class OrganizationDetailView(OrganizationViewMixin, generics.RetrieveAPIView):
    serializer_class = OrganizationSerializer
    permission_classes = [IsOrganizationMemberReadOnlyOrAdmin]

    def get_object(self):
        return self.get_organization()


class MemberAddView(OrganizationViewMixin, generics.CreateAPIView):
    serializer_class = AddOrganizationMemberSerializer
    permission_classes = [IsOrganizationAdminOrOwner]

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["organization"] = self.get_organization()
        return context


class MemberRemoveView(OrganizationViewMixin, generics.DestroyAPIView):
    permission_classes = [IsOrganizationAdminOrOwner]

    def get_object(self):
        return get_object_or_404(
            OrganizationMembership,
            organization=self.get_organization(),
            user_id=self.kwargs["user_pk"],
            is_active=True,
        )

    def perform_destroy(self, instance):
        if instance.role == "OWNER":
            raise PermissionDenied("Cannot remove the organization owner.")
        instance.is_active = False
        instance.save(update_fields=["is_active"])

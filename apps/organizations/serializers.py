from django.contrib.auth import get_user_model
from rest_framework import serializers

from .models import Organization, OrganizationMembership, OrganizationRole

User = get_user_model()


class _UserBasicSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username")
        read_only_fields = fields


class _UserAdminSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "email")
        read_only_fields = fields


class OrganizationSerializer(serializers.ModelSerializer):
    created_by = _UserBasicSerializer(read_only=True)

    class Meta:
        model = Organization
        fields = ("id", "name", "description", "created_by", "created_at", "updated_at", "is_active")
        read_only_fields = ("id", "created_by", "created_at", "updated_at", "is_active")


class OrganizationMembershipSerializer(serializers.ModelSerializer):
    """Member view: id, username, role only."""
    user = _UserBasicSerializer(read_only=True)

    class Meta:
        model = OrganizationMembership
        fields = ("id", "user", "role")
        read_only_fields = ("id", "user")


class OrganizationMembershipAdminSerializer(OrganizationMembershipSerializer):
    """Admin view: extends member view with email, joined_at, is_active."""
    user = _UserAdminSerializer(read_only=True)

    class Meta(OrganizationMembershipSerializer.Meta):
        fields = OrganizationMembershipSerializer.Meta.fields + ("joined_at", "is_active")
        read_only_fields = OrganizationMembershipSerializer.Meta.read_only_fields + ("joined_at", "is_active")


class AddMemberSerializer(serializers.Serializer):
    """Accepts user_id and optional role for the add-member service call."""
    user_id = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))
    role = serializers.ChoiceField(
        choices=[OrganizationRole.ADMIN, OrganizationRole.MEMBER],
        default=OrganizationRole.MEMBER,
    )
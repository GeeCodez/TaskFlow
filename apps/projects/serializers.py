from django.contrib.auth import get_user_model
from rest_framework import serializers
from apps.projects.rules import MAX_BULK_ADD_MEMBERS
from .models import Project, ProjectMembership, ProjectRole, ProjectStatus

User = get_user_model()

BULK_ADD_MAX = MAX_BULK_ADD_MEMBERS


def _validate_project_name(value, organization_id, exclude_id=None):
    """Case-insensitive unique name check per organization."""
    qs = Project.objects.filter(organization_id=organization_id, name__iexact=value)
    if exclude_id:
        qs = qs.exclude(id=exclude_id)
    if qs.exists():
        raise serializers.ValidationError(
            "A project with this name already exists in this organization."
        )
    return value


class ProjectMemberUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username")
        read_only_fields = fields


class ProjectReadSerializer(serializers.ModelSerializer):
    owner = ProjectMemberUserSerializer(read_only=True)
    created_by = ProjectMemberUserSerializer(read_only=True)

    class Meta:
        model = Project
        fields = (
            "id", "organization", "name", "description", "status",
            "is_visible_to_org_admins", "created_by", "owner",
            "created_at", "updated_at",
        )
        read_only_fields = fields


class ProjectCreateSerializer(serializers.ModelSerializer):
    description = serializers.CharField(required=False, allow_blank=True, default="")

    class Meta:
        model = Project
        fields = ("name", "description")

    def validate_name(self, value):
        return _validate_project_name(value, self.context["organization_id"])


class ProjectUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255, required=False)
    description = serializers.CharField(allow_blank=True, required=False)
    status = serializers.ChoiceField(choices=ProjectStatus.choices, required=False)
    is_visible_to_org_admins = serializers.BooleanField(required=False)

    def validate_name(self, value):
        return _validate_project_name(
            value,
            self.context["organization_id"],
            exclude_id=self.context.get("project_id"),
        )


class ProjectMembershipReadSerializer(serializers.ModelSerializer):
    user = ProjectMemberUserSerializer(read_only=True)

    class Meta:
        model = ProjectMembership
        fields = ("id", "user", "role", "joined_at")
        read_only_fields = fields


class AddProjectMemberSerializer(serializers.Serializer):
    user_id = serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True))
    role = serializers.ChoiceField(choices=ProjectRole.choices, default=ProjectRole.MEMBER)


class BulkAddProjectMembersSerializer(serializers.Serializer):
    user_ids = serializers.ListField(
        child=serializers.PrimaryKeyRelatedField(queryset=User.objects.filter(is_active=True)),
        min_length=1,
        max_length=BULK_ADD_MAX,
    )
    role = serializers.ChoiceField(choices=ProjectRole.choices, default=ProjectRole.MEMBER)

    def validate_user_ids(self, value):
        seen = set()
        unique = []
        for user in value:
            if user.id not in seen:
                seen.add(user.id)
                unique.append(user)
        return unique


class UpdateProjectMemberRoleSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=ProjectRole.choices)

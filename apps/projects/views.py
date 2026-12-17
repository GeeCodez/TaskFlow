from django.shortcuts import get_object_or_404
from rest_framework import generics, permissions, status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.organizations.models import Organization
from apps.organizations.permissions import IsAdminOrOwner

from .exceptions import ProjectNotFound, ProjectPermissionDenied, ProjectValidationError
from .models import Project, ProjectMembership
from .permissions import (
    CanUpdateProject,
    CanManageProjectMembers,
    CanViewProject,
)
from .rules import can_view_project
from .serializers import (
    AddProjectMemberSerializer,
    BulkAddProjectMembersSerializer,
    ProjectCreateSerializer,
    ProjectMembershipReadSerializer,
    ProjectReadSerializer,
    ProjectUpdateSerializer,
    UpdateProjectMemberRoleSerializer,
)
from .services import (
    add_project_member,
    bulk_add_project_members,
    change_project_member_role,
    create_project,
    get_project_detail,
    list_project_members,
    list_projects,
    remove_project_member,
    update_project,
)
from .utils import get_accessible_project

def drf_exception(exc):
    if isinstance(exc, ProjectNotFound):
        raise NotFound(str(exc))
    if isinstance(exc, ProjectPermissionDenied):
        raise PermissionDenied(str(exc))
    if isinstance(exc, ProjectValidationError):
        raise ValidationError(str(exc))
    raise exc


class ProjectViewMixin:
    def get_organization(self):
        return get_object_or_404(
            Organization,
            pk=self.kwargs["organization_id"],
        )

    def get_project(self):
        return get_accessible_project(
            project_id=self.kwargs["project_id"],
            organization_id=self.kwargs["organization_id"],
            user=self.request.user
        )


class ProjectListCreateView(ProjectViewMixin, generics.ListCreateAPIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAuthenticated(), IsAdminOrOwner()]
        return [permissions.IsAuthenticated()]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return ProjectCreateSerializer
        return ProjectReadSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["organization_id"] = self.kwargs["organization_id"]
        return context

    def get_queryset(self):
        organization = self.get_organization()
        scope = self.request.query_params.get("scope", "all")
        try:
            return list_projects(
                organization=organization,
                actor=self.request.user,
                scope=scope,
            ).select_related("organization", "owner", "created_by").order_by("-created_at", "id")
        except (ProjectValidationError, ProjectNotFound, ProjectPermissionDenied) as exc:
            drf_exception(exc)

    def perform_create(self, serializer):
        organization = self.get_organization()
        try:
            serializer.instance = create_project(
                organization=organization,
                name=serializer.validated_data["name"],
                description=serializer.validated_data.get("description", ""),
                creator=self.request.user,
            )
        except (ProjectValidationError, ProjectNotFound, ProjectPermissionDenied) as exc:
            drf_exception(exc)


class ProjectDetailView(ProjectViewMixin, generics.RetrieveUpdateAPIView):
    lookup_url_kwarg = "project_id"
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        if self.request.method == "PATCH":
            return [permissions.IsAuthenticated(), CanUpdateProject()]
        return [permissions.IsAuthenticated(), CanViewProject()]

    def get_object(self):
        return self.get_project()

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return ProjectUpdateSerializer
        return ProjectReadSerializer

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["organization_id"] = self.kwargs["organization_id"]
        context["project_id"] = self.kwargs["project_id"]
        return context

    def update(self, request, *args, **kwargs):
        project = self.get_object()
        serializer = self.get_serializer(project, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        try:
            project = update_project(
                project=project,
                actor=request.user,
                fields=serializer.validated_data,
            )
        except (ProjectValidationError, ProjectNotFound, ProjectPermissionDenied) as exc:
            drf_exception(exc)
        return Response(ProjectReadSerializer(project).data)


class ProjectMemberListAddView(ProjectViewMixin, generics.ListCreateAPIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [permissions.IsAuthenticated(), CanManageProjectMembers()]
        return [permissions.IsAuthenticated(), CanViewProject()]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return AddProjectMemberSerializer
        return ProjectMembershipReadSerializer

    def get_queryset(self):
        project = self.get_project()
        try:
            return list_project_members(project=project, actor=self.request.user).select_related(
                "user"
            ).order_by("joined_at", "id")
        except (ProjectValidationError, ProjectNotFound, ProjectPermissionDenied) as exc:
            drf_exception(exc)

    def perform_create(self, serializer):
        project = self.get_project()
        try:
            membership = add_project_member(
                project=project,
                actor=self.request.user,
                user=serializer.validated_data["user_id"],
                role=serializer.validated_data["role"],
            )
        except (ProjectValidationError, ProjectNotFound, ProjectPermissionDenied) as exc:
            drf_exception(exc)
        serializer.instance = membership


class BulkAddProjectMembersView(ProjectViewMixin, generics.CreateAPIView):
    serializer_class = BulkAddProjectMembersSerializer
    permission_classes = [permissions.IsAuthenticated, CanManageProjectMembers]

    def create(self, request, *args, **kwargs):
        project = self.get_project()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = bulk_add_project_members(
                project=project,
                actor=request.user,
                users=serializer.validated_data["user_ids"],
                role=serializer.validated_data["role"],
            )
        except (ProjectValidationError, ProjectNotFound, ProjectPermissionDenied) as exc:
            drf_exception(exc)
        return Response(result, status=status.HTTP_200_OK)


class ProjectMemberDetailView(ProjectViewMixin, generics.UpdateAPIView, generics.DestroyAPIView):
    queryset = ProjectMembership.objects.all()
    lookup_url_kwarg = "membership_id"
    http_method_names = ["patch", "delete", "head", "options"]
    permission_classes = [permissions.IsAuthenticated, CanManageProjectMembers]
    serializer_class = UpdateProjectMemberRoleSerializer

    def get_membership(self):
        project = self.get_project()
        membership = get_object_or_404(
            ProjectMembership.objects.select_related("user"),
            pk=self.kwargs["membership_id"],
            project=project,
            is_active=True,
        )
        return project, membership

    def update(self, request, *args, **kwargs):
        project, membership = self.get_membership()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            membership = change_project_member_role(
                project=project,
                actor=request.user,
                membership=membership,
                new_role=serializer.validated_data["role"],
            )
        except (ProjectValidationError, ProjectNotFound, ProjectPermissionDenied) as exc:
            drf_exception(exc)
        return Response(ProjectMembershipReadSerializer(membership).data)

    def destroy(self, request, *args, **kwargs):
        project, membership = self.get_membership()
        try:
            remove_project_member(project=project, actor=request.user, membership=membership)
        except (ProjectValidationError, ProjectNotFound, ProjectPermissionDenied) as exc:
            drf_exception(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)

from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import BasePermission

from .models import Project
from .rules import (
    can_assign_manager_role,
    can_manage_members,
    can_view_project,
)
from .utils import get_accessible_project


class ProjectPermissionMixin:
    def _get_project(self, request, view):
        return get_accessible_project(
            project_id=view.kwargs["project_id"],
            organization_id=view.kwargs["organization_id"],
            user=request.user
        )


class CanViewProject(ProjectPermissionMixin, BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        self._get_project(request, view)
        # can view project is already checked in get_accessible_project, so we can just return True here
        return True


class CanUpdateProject(ProjectPermissionMixin, BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        project = self._get_project(request, view)
        if not (can_manage_members(project, request.user)):
            raise PermissionDenied("You do not have permission to update this project.")
        return True


class CanManageProjectMembers(ProjectPermissionMixin, BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        project = self._get_project(request, view)
        if not can_manage_members(project, request.user):
            raise PermissionDenied("You do not have permission to manage project members.")
        return True


class CanAssignProjectManager(ProjectPermissionMixin, BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        project = self._get_project(request, view)
        if not can_assign_manager_role(project, request.user):
            raise PermissionDenied("You do not have permission to assign the project manager role.")
        return True

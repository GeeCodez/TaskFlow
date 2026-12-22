from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.permissions import BasePermission
from django.core.exceptions import ValidationError as DjangoValidationError

from apps.projects.models import Project
from apps.projects.rules import get_active_project_membership, is_project_manager


class TaskPermissionMixin:
    def _get_membership(self, request, view):
        try:
            project = Project.objects.get(pk=view.kwargs["project_id"])
        except (Project.DoesNotExist, ValueError, DjangoValidationError, TypeError):
            raise NotFound("Project not found.")
        membership = get_active_project_membership(project, request.user)
        if membership is None:
            raise NotFound("Project not found.")
        return project, membership


class CanViewTask(TaskPermissionMixin, BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        self._get_membership(request, view)
        return True


class CanManageTask(TaskPermissionMixin, BasePermission):
    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        project, _ = self._get_membership(request, view)
        if not is_project_manager(project, request.user):
            raise PermissionDenied("You do not have permission to manage this task.")
        return True

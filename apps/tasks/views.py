from django.db.models import Prefetch
from rest_framework.generics import get_object_or_404
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.projects.models import Project
from apps.projects.rules import get_active_project_membership

from .exceptions import TaskNotFound, TaskPermissionDenied, TaskValidationError
from .models import Task, TaskAssignment
from .permissions import CanManageTask
from .serializers import (
    SubmissionReadSerializer,
    TaskAssignSerializer,
    TaskReadSerializer,
    TaskReviewSerializer,
    TaskSubmitSerializer,
    TaskWriteSerializer,
)
from .services import (
    assign_collaborator,
    delete_task,
    list_submissions,
    remove_collaborator,
    review_task,
    submit_task,
    task_queryset_for_user,
    update_task,
)


class TaskErrorMixin:
    """Translate service exceptions into DRF ones, in one place."""

    def handle_exception(self, exc):
        if isinstance(exc, TaskNotFound):
            exc = NotFound(str(exc))
        elif isinstance(exc, TaskPermissionDenied):
            exc = PermissionDenied(str(exc))
        elif isinstance(exc, TaskValidationError):
            exc = ValidationError(str(exc))
        return super().handle_exception(exc)


class TaskViewSet(TaskErrorMixin, viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def _get_project(self):
        return get_object_or_404(Project, pk=self.kwargs["project_id"])

    def get_queryset(self):
        if "project_id" in self.kwargs:
            project = self._get_project()
        else:
            task = get_object_or_404(Task.objects.select_related("project"), pk=self.kwargs["pk"])
            project = task.project

        if get_active_project_membership(project, self.request.user) is None:
            raise NotFound("Project not found.")

        return task_queryset_for_user(project=project, user=self.request.user).prefetch_related(
            Prefetch(
                "assignments",
                queryset=TaskAssignment.objects.filter(is_active=True).select_related("user"),
                to_attr="active_assignments",
            )
        )

    def get_object(self):
        # For detail/update/delete/assign/remove, fetch task by id directly
        task = get_object_or_404(Task.objects.select_related("project"), pk=self.kwargs["pk"])
        # Verify user is active project member
        if get_active_project_membership(task.project, self.request.user) is None:
            raise NotFound("Task not found.")
        # Re-fetch through queryset for prefetch
        return task_queryset_for_user(project=task.project, user=self.request.user).prefetch_related(
            Prefetch(
                "assignments",
                queryset=TaskAssignment.objects.filter(is_active=True).select_related("user"),
                to_attr="active_assignments",
            )
        ).get(pk=task.pk)

    def get_permissions(self):
        if self.action == "create":
            return [IsAuthenticated(), CanManageTask()]
        return [IsAuthenticated()]

    def get_serializer_class(self):
        if self.action in ["create", "update", "partial_update"]:
            return TaskWriteSerializer
        return TaskReadSerializer

    def list(self, request, *args, **kwargs):
        serializer = self.get_serializer(self.get_queryset(), many=True)
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        project = self._get_project()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        task = Task.objects.create(project=project, created_by=request.user, **serializer.validated_data)
        task = self.get_queryset().get(pk=task.pk)
        return Response(TaskReadSerializer(task).data, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        task = self.get_object()
        serializer = self.get_serializer(task, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        task = update_task(task=task, actor=request.user, fields=serializer.validated_data)
        task = self.get_queryset().get(pk=task.pk)
        return Response(TaskReadSerializer(task).data)

    def destroy(self, request, *args, **kwargs):
        task = self.get_object()
        delete_task(task=task, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"], url_path="assign")
    def assign(self, request, *args, **kwargs):
        task = self.get_object()
        serializer = TaskAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        assign_collaborator(task=task, actor=request.user, user_id=serializer.validated_data["user_id"])
        task = self.get_queryset().get(pk=task.pk)
        return Response(TaskReadSerializer(task).data)

    @action(detail=True, methods=["delete"], url_path="assign/(?P<user_id>[^/.]+)")
    def remove_assign(self, request, *args, **kwargs):
        task = self.get_object()
        remove_collaborator(task=task, actor=request.user, user_id=kwargs["user_id"])
        task = self.get_queryset().get(pk=task.pk)
        return Response(TaskReadSerializer(task).data)


class TaskSubmissionViewSet(TaskErrorMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    def get_task(self):
        task = get_object_or_404(
            Task.objects.select_related("project"), pk=self.kwargs["task_id"]
        )
        if get_active_project_membership(task.project, self.request.user) is None:
            raise NotFound("Task not found.")
        return task

    def list(self, request, *args, **kwargs):
        submissions = list_submissions(task=self.get_task(), actor=request.user)
        return Response(SubmissionReadSerializer(submissions, many=True).data)

    def create(self, request, *args, **kwargs):
        task = self.get_task()
        serializer = TaskSubmitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        submission = submit_task(task=task, actor=request.user, **serializer.validated_data)
        return Response(SubmissionReadSerializer(submission).data, status=status.HTTP_201_CREATED)

    @action(detail=False, methods=["post"])
    def review(self, request, *args, **kwargs):
        task = self.get_task()
        serializer = TaskReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        submission = review_task(task=task, actor=request.user, **serializer.validated_data)
        return Response(SubmissionReadSerializer(submission).data)

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.projects.rules import get_active_project_membership
from apps.projects.models import ProjectRole

from .exceptions import TaskNotFound, TaskPermissionDenied, TaskValidationError
from .models import Task, TaskAssignment, TaskSubmission, TaskStatus, SubmissionStatus
from .rules import can_view_submissions, is_active_assignee, is_task_completed


# Helper functions

def _require_membership(task, actor):
    """Check actor is an active project member. Returns membership or raises TaskNotFound."""
    membership = get_active_project_membership(task.project, actor)
    if membership is None:
        raise TaskNotFound("Task not found.")
    return membership


# Task operations

def get_task_detail(*, task, actor):
    """Get task detail if actor can see the project."""
    _require_membership(task, actor)
    return task


def task_queryset_for_user(project, user):
    """Return tasks for a project if user is an active project member."""
    membership = get_active_project_membership(project, user)
    if membership is None:
        return Task.objects.none()
    return Task.objects.filter(project=project)


def update_task(*, task, actor, fields):
    """Update task fields (title, description, priority, due_date)."""
    if not fields:
        return task

    membership = _require_membership(task, actor)

    if is_task_completed(task):
        raise TaskPermissionDenied("This task is completed and cannot be modified.")

    if membership.role != ProjectRole.PROJECT_MANAGER:
        raise TaskPermissionDenied("You do not have permission to update this task.")

    update_fields = []
    if "title" in fields:
        task.title = fields["title"]
        update_fields.append("title")
    if "description" in fields:
        task.description = fields["description"]
        update_fields.append("description")
    if "priority" in fields:
        task.priority = fields["priority"]
        update_fields.append("priority")
    if "due_date" in fields:
        task.due_date = fields["due_date"]
        update_fields.append("due_date")

    if update_fields:
        update_fields.append("updated_at")
        task.save(update_fields=update_fields)

    return task


def delete_task(*, task, actor):
    """Delete a task (hard delete)."""
    membership = _require_membership(task, actor)

    if is_task_completed(task):
        raise TaskPermissionDenied("This task is completed and cannot be deleted.")
    if membership.role != ProjectRole.PROJECT_MANAGER:
        raise TaskPermissionDenied("You do not have permission to delete this task.")
    
    task.delete()


# Assignment operations

def _get_assignment(*, task, user):
    """Get existing assignment for task/user, or None."""
    return TaskAssignment.objects.filter(task=task, user=user).first()


@transaction.atomic
def assign_collaborator(*, task, actor, user_id):
    """Assign a user to a task. Creates or reactivates the assignment."""
    membership = _require_membership(task, actor)

    if is_task_completed(task):
        raise TaskPermissionDenied("This task is completed and cannot be modified.")

    if membership.role != ProjectRole.PROJECT_MANAGER:
        raise TaskPermissionDenied("You do not have permission to assign collaborators.")

    # Validate candidate is an active project member
    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        raise TaskValidationError("User not found.")

    candidate_membership = get_active_project_membership(task.project, user)
    if candidate_membership is None:
        raise TaskValidationError("The user is not an active member of this project.")

    # Create or reactivate assignment
    existing = _get_assignment(task=task, user=user)
    if existing:
        if existing.is_active:
            # Already assigned
            return existing
        # Reactivate
        existing.is_active = True
        existing.assigned_by = actor
        existing.save(update_fields=["is_active", "assigned_by"])
    else:
        # Create new
        existing = TaskAssignment.objects.create(
            task=task, user=user, assigned_by=actor
        )

    # Move to IN_PROGRESS if this is the first active assignment
    if task.status == TaskStatus.CREATED:
        task.status = TaskStatus.IN_PROGRESS
        task.save(update_fields=["status"])

    return existing


@transaction.atomic
def remove_collaborator(*, task, actor, user_id):
    """Soft-remove a collaborator from a task."""
    membership = _require_membership(task, actor)

    if is_task_completed(task):
        raise TaskPermissionDenied("This task is completed and cannot be modified.")

    if membership.role != ProjectRole.PROJECT_MANAGER:
        raise TaskPermissionDenied("You do not have permission to remove collaborators.")
    try:
        user = User.objects.get(id=user_id)
    except User.DoesNotExist:
        raise TaskValidationError("User not found.")

    assignment = _get_assignment(task=task, user=user)
    if assignment is None:
        raise TaskValidationError("This user is not assigned to this task.")

    if not assignment.is_active:
        raise TaskValidationError("This user has already been removed from this task.")

    assignment.is_active = False
    assignment.save(update_fields=["is_active"])

    return assignment


# Submission operations

def list_submissions(*, task, actor):
    """List submissions for a task, respecting visibility rules."""
    _require_membership(task, actor)
    if not can_view_submissions(task, actor):
        raise TaskPermissionDenied("You do not have permission to view these submissions.")
    return task.submissions.select_related(
        "submitted_by", "reviewed_by"
    ).order_by("-submitted_at", "-id")


@transaction.atomic
def submit_task(*, task, actor, link_to_task, description=""):
    """Submit work for a task. Creates submission and moves task to IN_REVIEW."""
    membership = _require_membership(task, actor)

    if is_task_completed(task):
        raise TaskPermissionDenied("This task is completed and cannot be modified.")

    if not is_active_assignee(task, actor):
        raise TaskPermissionDenied("You are not assigned to this task.")

    if task.status not in (TaskStatus.IN_PROGRESS, TaskStatus.REVISION_REQUIRED):
        raise TaskPermissionDenied("This task is not in a submittable state.")

    # Create submission and move to IN_REVIEW atomically
    submission = TaskSubmission.objects.create(
        task=task,
        submitted_by=actor,
        link_to_task=link_to_task,
        description=description,
    )

    task.status = TaskStatus.IN_REVIEW
    task.save(update_fields=["status"])

    return submission


@transaction.atomic
def review_task(*, task, actor, decision, review_comment=""):
    """Review the latest submission. Approve or reject, updating task status."""
    membership = _require_membership(task, actor)

    if is_task_completed(task):
        raise TaskPermissionDenied("This task is completed and cannot be modified.")

    # Only PM or REVIEWER can review
    if membership.role not in (ProjectRole.PROJECT_MANAGER, ProjectRole.REVIEWER):
        raise TaskPermissionDenied("You do not have permission to review submissions.")

    if task.status != TaskStatus.IN_REVIEW:
        raise TaskPermissionDenied("This task is not in review.")

    # Get latest submission
    latest_submission = task.submissions.order_by("-submitted_at").first()
    if latest_submission is None:
        raise TaskValidationError("No submission found for this task.")

    # Self-review prevention
    if latest_submission.submitted_by_id == actor.pk:
        raise TaskPermissionDenied("You cannot review your own submission.")

    # Validate rejection comment
    if decision == SubmissionStatus.REJECTED and (not review_comment or not review_comment.strip()):
        raise TaskValidationError("A review comment is required when rejecting.")

    # Update submission and task status atomically
    latest_submission.status = decision
    latest_submission.reviewed_by = actor
    latest_submission.review_comment = review_comment
    latest_submission.reviewed_at = timezone.now()
    latest_submission.save(update_fields=["status", "reviewed_by", "review_comment", "reviewed_at"])

    if decision == SubmissionStatus.APPROVED:
        task.status = TaskStatus.COMPLETED
    else:
        task.status = TaskStatus.REVISION_REQUIRED

    task.save(update_fields=["status"])

    return latest_submission

from apps.projects.rules import get_active_project_membership, is_project_manager
from apps.projects.models import ProjectRole

from .models import TaskStatus


def is_active_assignee(task, user):
    """Check if user has an active assignment to the task."""
    return task.assignments.filter(user=user, is_active=True).exists()


def can_view_submissions(task, user):
    """
    Determine if a user can view submissions for a task.
    PROJECT_MANAGER and REVIEWER: all tasks in projects they can see.
    MEMBER: only tasks they are actively assigned to.
    """
    membership = get_active_project_membership(task.project, user)
    if membership is None:
        return False

    if membership.role in (ProjectRole.PROJECT_MANAGER, ProjectRole.REVIEWER):
        return True

    if membership.role == ProjectRole.MEMBER:
        return is_active_assignee(task, user)

    return False


def is_task_completed(task):
    """Check if task is in COMPLETED status (terminal state)."""
    return task.status == TaskStatus.COMPLETED

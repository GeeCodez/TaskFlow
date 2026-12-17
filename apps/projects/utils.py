from rest_framework.exceptions import NotFound

from .models import Project
from .services import can_view_project


def get_accessible_project(*, project_id, organization_id, user):
    """Reusable project retrieval logic for views Mixins and DRF permissions."""
    try:
        project = Project.objects.select_related(
            "organization",
            "owner",
            "created_by",
        ).get(
            pk=project_id,
            organization_id=organization_id,
        )
    except Project.DoesNotExist:
        raise NotFound("Project not found.")

    if not can_view_project(project, user):
        raise NotFound("Project not found.")

    return project
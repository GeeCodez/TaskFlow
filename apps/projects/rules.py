from django.db.models import Q

from apps.organizations.models import OrganizationMembership, OrganizationRole
from apps.organizations.utils import get_active_org_membership, require_active_org_member

from .exceptions import ProjectValidationError
from .models import ProjectStatus, ProjectMembership, ProjectRole

# Project-level predicates

def get_active_project_membership(project, user):
    return ProjectMembership.objects.filter(
        project=project, user=user, is_active=True
    ).first()


def is_project_owner(project, user):
    return project.owner_id == user.pk


def is_project_manager(project, user):
    membership = get_active_project_membership(project, user)
    return membership is not None and membership.role == ProjectRole.PROJECT_MANAGER


def can_view_project(project, user, org_membership=None):
    """
    Determine if a user can view a project based on their membership and the project's visibility settings.
    Org OWNER: all projects.
    Active project member: their projects.
    Org ADMIN: visible projects + projects they are a member of.
    """
    if org_membership is None:
        org_membership = get_active_org_membership(project.organization, user)
    if org_membership is None:
        return False
    if org_membership.role == OrganizationRole.OWNER:
        return True
    if get_active_project_membership(project, user) is not None:
        return True
    if org_membership.role == OrganizationRole.ADMIN and project.is_visible_to_org_admins:
        return True
    return False


def can_manage_members(project, user):
    return is_project_owner(project, user) or is_project_manager(project, user)


def can_assign_manager_role(project, user):
    return is_project_owner(project, user)


def require_project_membership(project, membership):
    """Raise if membership does not belong to the given project."""
    if membership.project_id != project.pk:
        raise ProjectValidationError("This membership does not belong to this project.")
    
    
MAX_BULK_ADD_MEMBERS = 20

def _require_not_archived(project):
    if project.status == ProjectStatus.ARCHIVED:
        raise ProjectValidationError("This project is archived and cannot be modified.")

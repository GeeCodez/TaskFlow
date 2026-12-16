from django.db.models import Q

from apps.organizations.models import OrganizationRole
from apps.organizations.utils import get_active_org_membership, require_active_org_member

from .exceptions import ProjectValidationError
from .models import Project, ProjectMembership, ProjectRole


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


# Queryset builder

def project_queryset_for_user(organization, user, scope="all"):
    """
    scope='all'  — everything the user can see per the visibility matrix.
    scope='mine' — only projects where the user has an active membership.
    """
    if scope not in ("all", "mine"):
        raise ProjectValidationError("scope must be 'all' or 'mine'.")

    org_membership = get_active_org_membership(organization, user)
    if org_membership is None:
        return Project.objects.none()

    base = Project.objects.filter(organization=organization)
    member_ids = ProjectMembership.objects.filter(
        user=user, is_active=True, project__organization=organization
    ).values_list("project_id", flat=True)

    if scope == "mine":
        return base.filter(id__in=member_ids)

    if org_membership.role == OrganizationRole.OWNER:
        return base

    if org_membership.role == OrganizationRole.ADMIN:
        return base.filter(Q(is_visible_to_org_admins=True) | Q(id__in=member_ids))

    return base.filter(id__in=member_ids)

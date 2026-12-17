from django.db import transaction
from django.db.models import Q

from apps.organizations.models import OrganizationRole
from apps.organizations.utils import require_active_organization

from .exceptions import ProjectNotFound, ProjectPermissionDenied, ProjectValidationError
from .models import Project, ProjectMembership, ProjectRole, ProjectStatus
from .rules import (
    can_assign_manager_role,
    can_manage_members,
    can_view_project,
    get_active_org_membership,
    is_project_owner,
    is_project_manager,
    require_active_org_member,
    require_project_membership,
    _require_not_archived,
    MAX_BULK_ADD_MEMBERS
)

# ---------------------------------------------------------------------------
# Project operations
# ---------------------------------------------------------------------------

@transaction.atomic
def create_project(*, organization, name, description="", creator):
    require_active_organization(organization)

    org_membership = get_active_org_membership(organization, creator)
    if org_membership is None:
        raise ProjectPermissionDenied("You must be an active member of this organization.")
    if org_membership.role not in (OrganizationRole.OWNER, OrganizationRole.ADMIN):
        raise ProjectPermissionDenied("You do not have permission to create projects.")

    project = Project.objects.create(
        organization=organization,
        name=name,
        description=description,
        created_by=creator,
        owner=creator,
    )
    ProjectMembership.objects.create(
        project=project,
        user=creator,
        role=ProjectRole.PROJECT_MANAGER,
        added_by=creator,
    )
    return project


def get_project_detail(*, project, actor):
    if not can_view_project(project, actor):
        raise ProjectNotFound("Project not found.")
    return project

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

def list_projects(*, organization, actor, scope="all"):
    try:
        return project_queryset_for_user(organization, actor, scope=scope)
    except ValueError as exc:
        raise ProjectValidationError(str(exc)) from exc


def update_project(*, project, actor, fields):
    if not fields:
        return project

    require_active_organization(project.organization)

    owner = is_project_owner(project, actor)
    manager = is_project_manager(project, actor)

    if not owner and not manager:
        raise ProjectPermissionDenied("You do not have permission to update this project.")

    restricted = set(fields.keys()) - {"status"}
    if not owner and restricted:
        raise ProjectPermissionDenied("You do not have permission to update those fields.")

    if project.status == ProjectStatus.ARCHIVED:
        if not owner:
            raise ProjectPermissionDenied("Only the project owner can edit an archived project.")
        non_status = set(fields.keys()) - {"status"}
        if non_status:
            raise ProjectValidationError("Archived projects can only have their status changed.")

    update_fields = []
    if "name" in fields:
        project.name = fields["name"]
        update_fields.append("name")
    if "description" in fields:
        project.description = fields["description"]
        update_fields.append("description")
    if "status" in fields:
        project.status = fields["status"]
        update_fields.append("status")
    if "is_visible_to_org_admins" in fields:
        project.is_visible_to_org_admins = fields["is_visible_to_org_admins"]
        update_fields.append("is_visible_to_org_admins")

    if update_fields:
        update_fields.append("updated_at")
        project.save(update_fields=update_fields)

    return project


# ---------------------------------------------------------------------------
# Membership operations
# ---------------------------------------------------------------------------

def _create_or_reactivate(*, project, user, role, added_by):
    existing = ProjectMembership.objects.filter(project=project, user=user).first()
    if existing:
        if existing.is_active:
            return existing, "already_active", existing.role != role
        existing.is_active = True
        existing.role = role
        existing.added_by = added_by
        existing.save(update_fields=["is_active", "role", "added_by"])
        return existing, "reactivated", False
    membership = ProjectMembership.objects.create(
        project=project, user=user, role=role, added_by=added_by
    )
    return membership, "added", False


def list_project_members(*, project, actor):
    if not can_view_project(project, actor):
        raise ProjectNotFound("Project not found.")
    return ProjectMembership.objects.filter(
        project=project, is_active=True
    ).select_related("user")


@transaction.atomic
def add_project_member(*, project, actor, user, role=ProjectRole.MEMBER):
    require_active_organization(project.organization)
    _require_not_archived(project)

    if not can_manage_members(project, actor):
        raise ProjectPermissionDenied("You do not have permission to add members.")

    if role == ProjectRole.PROJECT_MANAGER and not can_assign_manager_role(project, actor):
        raise ProjectPermissionDenied("You do not have permission to assign the project manager role.")

    require_active_org_member(project.organization, user)

    Project.objects.select_for_update().get(pk=project.pk)
    membership, _, role_ignored = _create_or_reactivate(project=project, user=user, role=role, added_by=actor)
    membership.role_was_ignored = role_ignored
    return membership


@transaction.atomic
def bulk_add_project_members(*, project, actor, users, role=ProjectRole.MEMBER):
    require_active_organization(project.organization)
    _require_not_archived(project)

    if not can_manage_members(project, actor):
        raise ProjectPermissionDenied("You do not have permission to add members.")

    if role == ProjectRole.PROJECT_MANAGER and not can_assign_manager_role(project, actor):
        raise ProjectPermissionDenied("You do not have permission to assign the project manager role.")

    # Service-layer deduplication (serializer also deduplicates, but services must be self-contained)
    seen = set()
    unique_users = []
    for user in users:
        if user.pk not in seen:
            seen.add(user.pk)
            unique_users.append(user)

    if not unique_users or len(unique_users) > MAX_BULK_ADD_MEMBERS:
        raise ProjectValidationError(
            f"Batch must contain between 1 and {MAX_BULK_ADD_MEMBERS} users."
        )

    ineligible = [
        str(u.pk)
        for u in unique_users
        if get_active_org_membership(project.organization, u) is None
    ]
    if ineligible:
        raise ProjectValidationError(
            f"The following users are not active members of this organization: {', '.join(ineligible)}"
        )

    Project.objects.select_for_update().get(pk=project.pk)

    result = {"added": [], "reactivated": [], "already_active": []}
    for user in unique_users:
        _, status, _ = _create_or_reactivate(project=project, user=user, role=role, added_by=actor)
        result[status].append(str(user.pk))

    return result


def change_project_member_role(*, project, actor, membership, new_role):
    require_active_organization(project.organization)
    _require_not_archived(project)

    require_project_membership(project, membership)

    if not membership.is_active:
        raise ProjectValidationError("This membership is no longer active.")

    if is_project_owner(project, membership.user):
        raise ProjectPermissionDenied("You cannot change the project owner's role.")

    if new_role == ProjectRole.PROJECT_MANAGER:
        if not can_assign_manager_role(project, actor):
            raise ProjectPermissionDenied("You do not have permission to assign the project manager role.")
    else:
        if not can_manage_members(project, actor):
            raise ProjectPermissionDenied("You do not have permission to change member roles.")
        if not is_project_owner(project, actor) and membership.role == ProjectRole.PROJECT_MANAGER:
            raise ProjectPermissionDenied("You do not have permission to change a project manager's role.")

    membership.role = new_role
    membership.save(update_fields=["role"])
    return membership


def remove_project_member(*, project, actor, membership):
    require_active_organization(project.organization)
    _require_not_archived(project)

    require_project_membership(project, membership)

    if not membership.is_active:
        raise ProjectValidationError("This member has already been removed.")

    if is_project_owner(project, membership.user):
        raise ProjectPermissionDenied("You cannot remove the project owner.")

    if not can_manage_members(project, actor):
        raise ProjectPermissionDenied("You do not have permission to remove members.")

    if not is_project_owner(project, actor) and membership.role == ProjectRole.PROJECT_MANAGER:
        raise ProjectPermissionDenied("You do not have permission to remove a project manager.")

    membership.is_active = False
    membership.save(update_fields=["is_active"])
    return membership

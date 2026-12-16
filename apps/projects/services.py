from django.db import transaction

from apps.organizations.models import OrganizationRole
from apps.organizations.utils import require_active_organization

from .models import Project, ProjectMembership, ProjectRole, ProjectStatus
from .rules import (
    can_assign_manager_role,
    can_manage_members,
    get_active_org_membership,
    get_active_project_membership,
    is_project_owner,
    is_project_manager,
    require_active_org_member,
)


def _require_active_org(organization):
    require_active_organization(organization)


def _require_not_archived(project):
    """Prevent operations on projects if the project is archived."""
    if project.status == ProjectStatus.ARCHIVED:
        raise ValueError("This project is archived and cannot be modified.")


# ---------------------------------------------------------------------------
# Project operations
# ---------------------------------------------------------------------------

@transaction.atomic
def create_project(*, organization, name, description="", creator):
    _require_active_org(organization)

    org_membership = get_active_org_membership(organization, creator)
    if org_membership is None:
        raise ValueError("You must be an active member of this organization.")
    if org_membership.role not in (OrganizationRole.OWNER, OrganizationRole.ADMIN):
        raise ValueError("You do not have permission to create projects.")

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


def update_project(*, project, actor, fields):
    """
    fields: dict of the fields the client wants to change.
    Project Owner may update name, description, status, is_visible_to_org_admins.
    PROJECT_MANAGER may update status only (not while archived, and cannot restore).
    """
    if not fields:
        return project

    _require_active_org(project.organization)

    owner = is_project_owner(project, actor)
    manager = is_project_manager(project, actor)

    if not owner and not manager:
        raise ValueError("You do not have permission to update this project.")

    restricted = set(fields.keys()) - {"status"}
    if not owner and restricted:
        raise ValueError("You do not have permission to update those fields.")

    if project.status == ProjectStatus.ARCHIVED:
        if not owner:
            raise ValueError("Only the project owner can edit an archived project.")
        non_status = set(fields.keys()) - {"status"}
        if non_status:
            raise ValueError("Archived projects can only have their status changed.")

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
            return existing, "already_active"
        existing.is_active = True
        existing.role = role
        existing.added_by = added_by
        existing.save(update_fields=["is_active", "role", "added_by"])
        return existing, "reactivated"
    membership = ProjectMembership.objects.create(
        project=project, user=user, role=role, added_by=added_by
    )
    return membership, "added"


def add_project_member(*, project, actor, user, role=ProjectRole.MEMBER):
    _require_active_org(project.organization)
    _require_not_archived(project)

    if not can_manage_members(project, actor):
        raise ValueError("You do not have permission to add members.")

    if role == ProjectRole.PROJECT_MANAGER and not can_assign_manager_role(project, actor):
        raise ValueError("You do not have permission to assign the project manager role.")

    require_active_org_member(project.organization, user)

    membership, _ = _create_or_reactivate(project=project, user=user, role=role, added_by=actor)
    return membership


@transaction.atomic
def bulk_add_project_members(*, project, actor, users, role=ProjectRole.MEMBER):
    _require_active_org(project.organization)
    _require_not_archived(project)

    if not can_manage_members(project, actor):
        raise ValueError("You do not have permission to add members.")

    if role == ProjectRole.PROJECT_MANAGER and not can_assign_manager_role(project, actor):
        raise ValueError("You do not have permission to assign the project manager role.")

    # Validate all users are active org members before writing anything
    ineligible = []
    for user in users:
        if get_active_org_membership(project.organization, user) is None:
            ineligible.append(str(user.pk))
    if ineligible:
        raise ValueError(f"The following users are not active members of this organization: {', '.join(ineligible)}")

    result = {"added": [], "reactivated": [], "already_active": []}
    for user in users:
        _, status = _create_or_reactivate(project=project, user=user, role=role, added_by=actor)
        result[status].append(str(user.pk))

    return result


def change_project_member_role(*, project, actor, membership, new_role):
    _require_active_org(project.organization)
    _require_not_archived(project)

    if not membership.is_active:
        raise ValueError("This membership is no longer active.")

    target_user = membership.user
    if is_project_owner(project, target_user):
        raise ValueError("You cannot change the project owner's role.")

    if new_role == ProjectRole.PROJECT_MANAGER:
        if not can_assign_manager_role(project, actor):
            raise ValueError("You do not have permission to assign the project manager role.")
    else:
        if not can_manage_members(project, actor):
            raise ValueError("You do not have permission to change member roles.")
        if not is_project_owner(project, actor) and membership.role == ProjectRole.PROJECT_MANAGER:
            raise ValueError("You do not have permission to change a project manager's role.")

    membership.role = new_role
    membership.save(update_fields=["role"])
    return membership


def remove_project_member(*, project, actor, membership):
    _require_active_org(project.organization)
    _require_not_archived(project)

    if not membership.is_active:
        raise ValueError("This member has already been removed.")

    if is_project_owner(project, membership.user):
        raise ValueError("You cannot remove the project owner.")

    if not can_manage_members(project, actor):
        raise ValueError("You do not have permission to remove members.")

    if not is_project_owner(project, actor) and membership.role == ProjectRole.PROJECT_MANAGER:
        raise ValueError("You do not have permission to remove a project manager.")

    membership.is_active = False
    membership.save(update_fields=["is_active"])
    return membership

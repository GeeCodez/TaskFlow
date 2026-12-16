from django.db import transaction

from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.organizations.utils import get_active_membership, require_active_organization

ADMIN_ROLES = (OrganizationRole.OWNER, OrganizationRole.ADMIN)


# Helpers

def _require_active_org(organization):
    require_active_organization(organization)


def _active_owner_count(organization):
    return OrganizationMembership.objects.filter(
        organization=organization, role=OrganizationRole.OWNER, is_active=True
    ).count()


# Organization operations

@transaction.atomic
def create_organization(*, name: str, description: str = "", creator) -> Organization:
    """Create org and OWNER membership atomically."""
    organization = Organization.objects.create(
        name=name,
        description=description,
        created_by=creator,
    )
    OrganizationMembership.objects.create(
        organization=organization,
        user=creator,
        role=OrganizationRole.OWNER,
    )
    return organization


def update_organization(*, organization, name=None, description=None) -> Organization:
    """Update permitted fields. Skips fields not supplied."""
    _require_active_org(organization)
    if name is not None:
        name = name.strip()
        if not name:
            raise ValueError("Organization name cannot be blank.")
        organization.name = name
    if description is not None:
        organization.description = description
    organization.save(update_fields=["name", "description"])
    return organization


def deactivate_organization(*, organization) -> Organization:
    """Soft-deactivate the organization."""
    _require_active_org(organization)
    organization.is_active = False
    organization.save(update_fields=["is_active"])
    return organization


# Membership operations

def add_organization_member(*, organization, user, role=OrganizationRole.MEMBER) -> OrganizationMembership:
    """Add user to org. Reactivates an existing inactive membership instead of creating a duplicate."""
    _require_active_org(organization)

    if role == OrganizationRole.OWNER:
        raise ValueError("You cannot assign the owner role when adding a member.")

    existing = OrganizationMembership.objects.filter(
        organization=organization, user=user
    ).first()

    if existing:
        if existing.is_active:
            raise ValueError("This user is already a member of this organization.")
        existing.is_active = True
        existing.role = role
        existing.save(update_fields=["is_active", "role"])
        return existing

    return OrganizationMembership.objects.create(
        organization=organization,
        user=user,
        role=role,
    )


def _check_orphan_guard(organization, user):
    """Raise if the target delete user owns any non-archived project in this organization."""
    from apps.projects.models import Project, ProjectStatus
    blocking = Project.objects.filter(
        organization=organization,
        owner=user,
    ).exclude(status=ProjectStatus.ARCHIVED).values("id", "name")
    if blocking.exists():
        names = ", ".join(p["name"] for p in blocking)
        raise ValueError(
            f"Cannot remove this member because they own active project(s): {names}."
        )


def remove_organization_member(*, organization, actor, target_membership) -> OrganizationMembership:
    """Deactivate a membership. Protects owners and enforces actor role rules."""
    _require_active_org(organization)

    if not target_membership.is_active:
        raise ValueError("This member has already been removed.")

    if target_membership.role == OrganizationRole.OWNER:
        raise ValueError("You cannot remove the organization owner.")

    actor_membership = get_active_membership(organization, actor)
    if actor_membership is None or actor_membership.role not in ADMIN_ROLES:
        raise ValueError("You do not have permission to remove members.")

    if (
        actor_membership.role == OrganizationRole.ADMIN
        and target_membership.role == OrganizationRole.ADMIN
    ):
        raise ValueError("You do not have permission to remove another admin.")

    _check_orphan_guard(organization, target_membership.user)
    target_membership.is_active = False
    target_membership.save(update_fields=["is_active"])
    return target_membership


def leave_organization(*, organization, user) -> OrganizationMembership:
    """User removes themselves. Blocks the last owner from leaving."""
    _require_active_org(organization)

    membership = get_active_membership(organization, user)
    if membership is None:
        raise ValueError("You are not a member of this organization.")

    if membership.role == OrganizationRole.OWNER and _active_owner_count(organization) <= 1:
        raise ValueError("You cannot leave because you are the only owner of this organization.")

    _check_orphan_guard(organization, user)
    membership.is_active = False
    membership.save(update_fields=["is_active"])
    return membership


def change_member_role(*, organization, actor, target_membership, new_role) -> OrganizationMembership:
    """Change a member's role. Enforces ADMIN/OWNER role-change rules."""
    _require_active_org(organization)

    if new_role == OrganizationRole.OWNER:
        raise ValueError("You cannot assign the owner role this way.")

    if target_membership.role == OrganizationRole.OWNER:
        raise ValueError("You cannot change the role of the organization owner.")

    actor_membership = get_active_membership(organization, actor)
    if actor_membership is None or actor_membership.role not in ADMIN_ROLES:
        raise ValueError("You do not have permission to change member roles.")

    if (
        actor_membership.role == OrganizationRole.ADMIN
        and target_membership.role == OrganizationRole.ADMIN
    ):
        raise ValueError("You do not have permission to change another admin's role.")

    target_membership.role = new_role
    target_membership.save(update_fields=["role"])
    return target_membership


@transaction.atomic
def transfer_organization_ownership(*, organization, current_owner, new_owner_user) -> OrganizationMembership:
    """Transfer ownership to an existing active member. Previous owner becomes admin."""
    _require_active_org(organization)

    owner_membership = get_active_membership(organization, current_owner)
    if owner_membership is None or owner_membership.role != OrganizationRole.OWNER:
        raise ValueError("You do not have permission to transfer ownership.")

    new_owner_membership = get_active_membership(organization, new_owner_user)
    if new_owner_membership is None:
        raise ValueError("The specified user is not a member of this organization.")

    if new_owner_membership.role == OrganizationRole.OWNER:
        raise ValueError("The specified user is already the owner of this organization.")

    owner_membership.role = OrganizationRole.ADMIN
    owner_membership.save(update_fields=["role"])

    new_owner_membership.role = OrganizationRole.OWNER
    new_owner_membership.save(update_fields=["role"])

    return new_owner_membership

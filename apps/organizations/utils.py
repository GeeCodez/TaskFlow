from apps.organizations.models import OrganizationMembership


def get_active_membership(org_id, user):
    return OrganizationMembership.objects.filter(
        organization_id=org_id,
        organization__is_active=True,
        user=user,
        is_active=True,
    ).first()


def get_active_org_membership(organization, user):
    """Instance-accepting variant of get_active_membership."""
    return get_active_membership(organization.pk, user)


def require_active_org_member(organization, user):
    if get_active_org_membership(organization, user) is None:
        raise ValueError("You must be an active member of this organization.")


def require_active_organization(organization):
    if not organization.is_active:
        raise ValueError("This organization is no longer active.")


def get_active_org_queryset(user):
    """Return organizations where user has an active membership."""
    from .models import Organization
    return Organization.objects.filter(
        memberships__user=user, memberships__is_active=True, is_active=True
    )


def get_active_members_queryset(organization):
    """Return active memberships for an organization."""
    return OrganizationMembership.objects.filter(
        organization=organization, is_active=True
    )

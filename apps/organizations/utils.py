from apps.organizations.models import OrganizationMembership


def get_active_membership(org_id, user):
    return OrganizationMembership.objects.filter(
        organization_id=org_id,
        organization__is_active=True,
        user=user,
        is_active=True,
    ).first()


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

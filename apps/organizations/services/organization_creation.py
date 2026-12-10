from django.db import transaction

from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole


@transaction.atomic
def create_organization(*, name: str, description: str = "", creator) -> Organization:
    """
    Create an organization and make the creator its owner in one atomic transaction.

    Steps:
      1. Create the Organization.
      2. Create an OrganizationMembership for the creator.
      3. Assign the OWNER role to that membership.
      4. Both writes succeed or both are rolled back.

    Returns the newly created Organization instance.
    """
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

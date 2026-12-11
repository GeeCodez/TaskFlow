from django.contrib.auth import get_user_model

from apps.organizations.services.organization_services import (
    add_organization_member,
    create_organization,
)
from apps.organizations.models import OrganizationRole

User = get_user_model()


def make_user(email, username):
    return User.objects.create_user(email=email, username=username, password="Test-pass-1234!")


def make_org(name, creator):
    return create_organization(name=name, creator=creator)


def add_member(org, user, role=OrganizationRole.MEMBER):
    return add_organization_member(organization=org, user=user, role=role)

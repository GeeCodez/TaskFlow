import uuid
from unittest.mock import MagicMock

from django.test import TestCase

from apps.organizations.models import OrganizationMembership, OrganizationRole
from apps.organizations.permissions import IsActiveMember, IsAdminOrOwner, IsOwner
from apps.organizations.utils import get_active_membership, get_active_members_queryset, get_active_org_queryset

from .factories import add_member, make_org, make_user


def _make_view(org_id, lookup_kwarg="organization_id"):
    view = MagicMock()
    view.organization_lookup_kwarg = lookup_kwarg
    view.kwargs = {lookup_kwarg: str(org_id)}
    return view


def _make_request(user):
    req = MagicMock()
    req.user = user
    return req


class IsActiveMemberPermissionTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@p4.com", "p4owner")
        self.member = make_user("member@p4.com", "p4member")
        self.outsider = make_user("out@p4.com", "p4out")
        self.org = make_org("P4Org", self.owner)
        add_member(self.org, self.member)

    def test_active_member_allowed(self):
        self.assertTrue(IsActiveMember().has_permission(_make_request(self.member), _make_view(self.org.pk)))

    def test_owner_allowed(self):
        self.assertTrue(IsActiveMember().has_permission(_make_request(self.owner), _make_view(self.org.pk)))

    def test_outsider_denied(self):
        self.assertFalse(IsActiveMember().has_permission(_make_request(self.outsider), _make_view(self.org.pk)))

    def test_inactive_member_denied(self):
        m = OrganizationMembership.objects.get(organization=self.org, user=self.member)
        m.is_active = False
        m.save()
        self.assertFalse(IsActiveMember().has_permission(_make_request(self.member), _make_view(self.org.pk)))

    def test_guessed_uuid_denied(self):
        self.assertFalse(IsActiveMember().has_permission(_make_request(self.member), _make_view(uuid.uuid4())))

    def test_inactive_org_denied(self):
        self.org.is_active = False
        self.org.save()
        self.assertFalse(IsActiveMember().has_permission(_make_request(self.owner), _make_view(self.org.pk)))

    def test_unauthenticated_denied(self):
        req = MagicMock()
        req.user = MagicMock(is_authenticated=False)
        self.assertFalse(IsActiveMember().has_permission(req, _make_view(self.org.pk)))

    def test_cross_org_member_denied(self):
        other_org = make_org("OtherOrg", self.outsider)
        self.assertFalse(IsActiveMember().has_permission(_make_request(self.member), _make_view(other_org.pk)))


class IsAdminOrOwnerPermissionTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@p4b.com", "p4bowner")
        self.admin = make_user("admin@p4b.com", "p4badmin")
        self.member = make_user("member@p4b.com", "p4bmember")
        self.outsider = make_user("out@p4b.com", "p4bout")
        self.org = make_org("P4BOrg", self.owner)
        add_member(self.org, self.admin, OrganizationRole.ADMIN)
        add_member(self.org, self.member)

    def test_owner_allowed(self):
        self.assertTrue(IsAdminOrOwner().has_permission(_make_request(self.owner), _make_view(self.org.pk)))

    def test_admin_allowed(self):
        self.assertTrue(IsAdminOrOwner().has_permission(_make_request(self.admin), _make_view(self.org.pk)))

    def test_plain_member_denied(self):
        self.assertFalse(IsAdminOrOwner().has_permission(_make_request(self.member), _make_view(self.org.pk)))

    def test_outsider_denied(self):
        self.assertFalse(IsAdminOrOwner().has_permission(_make_request(self.outsider), _make_view(self.org.pk)))

    def test_guessed_uuid_denied(self):
        self.assertFalse(IsAdminOrOwner().has_permission(_make_request(self.owner), _make_view(uuid.uuid4())))


class IsOwnerPermissionTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@p4c.com", "p4cowner")
        self.admin = make_user("admin@p4c.com", "p4cadmin")
        self.member = make_user("member@p4c.com", "p4cmember")
        self.org = make_org("P4COrg", self.owner)
        add_member(self.org, self.admin, OrganizationRole.ADMIN)
        add_member(self.org, self.member)

    def test_owner_allowed(self):
        self.assertTrue(IsOwner().has_permission(_make_request(self.owner), _make_view(self.org.pk)))

    def test_admin_denied(self):
        self.assertFalse(IsOwner().has_permission(_make_request(self.admin), _make_view(self.org.pk)))

    def test_member_denied(self):
        self.assertFalse(IsOwner().has_permission(_make_request(self.member), _make_view(self.org.pk)))

    def test_guessed_uuid_denied(self):
        self.assertFalse(IsOwner().has_permission(_make_request(self.owner), _make_view(uuid.uuid4())))

    def test_pk_kwarg_also_resolves(self):
        self.assertTrue(IsOwner().has_permission(_make_request(self.owner), _make_view(self.org.pk, lookup_kwarg="pk")))


class QuerysetUtilTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@p4d.com", "p4downer")
        self.member = make_user("member@p4d.com", "p4dmember")
        self.outsider = make_user("out@p4d.com", "p4dout")
        self.org = make_org("P4DOrg", self.owner)
        add_member(self.org, self.member)

    def test_active_org_queryset_includes_own_org(self):
        self.assertIn(self.org, get_active_org_queryset(self.owner))

    def test_active_org_queryset_excludes_non_member(self):
        self.assertNotIn(self.org, get_active_org_queryset(self.outsider))

    def test_active_org_queryset_excludes_inactive_org(self):
        self.org.is_active = False
        self.org.save()
        self.assertNotIn(self.org, get_active_org_queryset(self.owner))

    def test_active_org_queryset_excludes_inactive_membership(self):
        m = OrganizationMembership.objects.get(organization=self.org, user=self.member)
        m.is_active = False
        m.save()
        self.assertNotIn(self.org, get_active_org_queryset(self.member))

    def test_active_members_queryset_scoped_to_org(self):
        other_org = make_org("OtherOrg", self.outsider)
        qs = get_active_members_queryset(self.org)
        self.assertTrue(qs.filter(user=self.owner).exists())
        self.assertFalse(qs.filter(user=self.outsider).exists())
        self.assertFalse(qs.filter(organization=other_org).exists())

    def test_active_members_queryset_excludes_inactive_members(self):
        m = OrganizationMembership.objects.get(organization=self.org, user=self.member)
        m.is_active = False
        m.save()
        self.assertFalse(get_active_members_queryset(self.org).filter(user=self.member).exists())

    def test_get_active_membership_returns_none_for_outsider(self):
        self.assertIsNone(get_active_membership(self.org, self.outsider))

    def test_get_active_membership_returns_none_for_inactive(self):
        m = OrganizationMembership.objects.get(organization=self.org, user=self.member)
        m.is_active = False
        m.save()
        self.assertIsNone(get_active_membership(self.org, self.member))

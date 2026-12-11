import uuid

from django.test import TestCase

from apps.organizations.models import OrganizationMembership, OrganizationRole
from apps.organizations.serializers import (
    AddMemberSerializer,
    OrganizationMembershipAdminSerializer,
    OrganizationMembershipSerializer,
    OrganizationSerializer,
)

from .factories import make_org, make_user


class OrganizationSerializerValidationTests(TestCase):

    def test_valid_input(self):
        s = OrganizationSerializer(data={"name": "Acme", "description": "A company"})
        self.assertTrue(s.is_valid(), s.errors)

    def test_name_only_is_valid(self):
        s = OrganizationSerializer(data={"name": "Acme"})
        self.assertTrue(s.is_valid(), s.errors)

    def test_name_required(self):
        s = OrganizationSerializer(data={})
        self.assertFalse(s.is_valid())
        self.assertIn("name", s.errors)

    def test_id_ignored(self):
        s = OrganizationSerializer(data={"name": "X", "id": str(uuid.uuid4())})
        s.is_valid()
        self.assertNotIn("id", s.validated_data)

    def test_created_by_ignored(self):
        user = make_user("ada@example.com", "ada")
        s = OrganizationSerializer(data={"name": "X", "created_by": str(user.id)})
        s.is_valid()
        self.assertNotIn("created_by", s.validated_data)

    def test_is_active_ignored(self):
        s = OrganizationSerializer(data={"name": "X", "is_active": False})
        s.is_valid()
        self.assertNotIn("is_active", s.validated_data)


class OrganizationSerializerOutputTests(TestCase):

    def setUp(self):
        self.user = make_user("ada@example.com", "ada")
        self.org = make_org("Acme", self.user)

    def test_expected_fields_present(self):
        data = OrganizationSerializer(self.org).data
        for f in ("id", "name", "description", "created_by", "created_at", "updated_at", "is_active"):
            self.assertIn(f, data)

    def test_created_by_is_nested(self):
        data = OrganizationSerializer(self.org).data
        self.assertIn("id", data["created_by"])
        self.assertIn("username", data["created_by"])

    def test_created_by_null_when_unset(self):
        self.org.created_by = None
        self.org.save()
        self.assertIsNone(OrganizationSerializer(self.org).data["created_by"])


class MembershipSerializerValidationTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.org = make_org("Acme", self.owner)
        self.member_user = make_user("member@example.com", "member")
        self.membership = OrganizationMembership.objects.create(
            organization=self.org, user=self.member_user, role=OrganizationRole.MEMBER
        )

    def test_valid_role_accepted(self):
        s = OrganizationMembershipSerializer(self.membership, data={"role": OrganizationRole.ADMIN}, partial=True)
        self.assertTrue(s.is_valid(), s.errors)

    def test_invalid_role_rejected(self):
        s = OrganizationMembershipSerializer(self.membership, data={"role": "SUPERUSER"}, partial=True)
        self.assertFalse(s.is_valid())
        self.assertIn("role", s.errors)

    def test_joined_at_ignored(self):
        s = OrganizationMembershipAdminSerializer(
            self.membership, data={"joined_at": "2020-01-01T00:00:00Z"}, partial=True
        )
        s.is_valid()
        self.assertNotIn("joined_at", s.validated_data)

    def test_is_active_ignored(self):
        s = OrganizationMembershipAdminSerializer(
            self.membership, data={"is_active": False}, partial=True
        )
        s.is_valid()
        self.assertNotIn("is_active", s.validated_data)


class MembershipSerializerVisibilityTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.org = make_org("Acme", self.owner)
        self.member_user = make_user("member@example.com", "member")
        self.membership = OrganizationMembership.objects.create(
            organization=self.org, user=self.member_user, role=OrganizationRole.MEMBER
        )

    def test_basic_view_has_id_user_role(self):
        data = OrganizationMembershipSerializer(self.membership).data
        for f in ("id", "role", "user"):
            self.assertIn(f, data)

    def test_basic_view_excludes_email(self):
        self.assertNotIn("email", OrganizationMembershipSerializer(self.membership).data["user"])

    def test_basic_view_excludes_joined_at_and_is_active(self):
        data = OrganizationMembershipSerializer(self.membership).data
        self.assertNotIn("joined_at", data)
        self.assertNotIn("is_active", data)

    def test_admin_view_includes_email_joined_at_is_active(self):
        data = OrganizationMembershipAdminSerializer(self.membership).data
        self.assertIn("email", data["user"])
        self.assertIn("joined_at", data)
        self.assertIn("is_active", data)


class AddMemberSerializerTests(TestCase):

    def setUp(self):
        self.user = make_user("ada@example.com", "ada")

    def test_valid_with_user_id_only(self):
        s = AddMemberSerializer(data={"user_id": self.user.pk})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["role"], OrganizationRole.MEMBER)

    def test_valid_with_admin_role(self):
        s = AddMemberSerializer(data={"user_id": self.user.pk, "role": OrganizationRole.ADMIN})
        self.assertTrue(s.is_valid(), s.errors)

    def test_owner_role_blocked(self):
        s = AddMemberSerializer(data={"user_id": self.user.pk, "role": OrganizationRole.OWNER})
        self.assertFalse(s.is_valid())
        self.assertIn("role", s.errors)

    def test_inactive_user_blocked(self):
        self.user.is_active = False
        self.user.save()
        s = AddMemberSerializer(data={"user_id": self.user.pk})
        self.assertFalse(s.is_valid())
        self.assertIn("user_id", s.errors)

    def test_nonexistent_user_rejected(self):
        s = AddMemberSerializer(data={"user_id": uuid.uuid4()})
        self.assertFalse(s.is_valid())
        self.assertIn("user_id", s.errors)

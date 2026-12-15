import uuid

from rest_framework.test import APIClient, APITestCase

from apps.organizations.models import OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import add_organization_member

from .factories import make_org, make_user


def auth(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def members_url(org):
    return f"/api/organizations/{org.pk}/members/"


def member_url(org, membership):
    return f"/api/organizations/{org.pk}/members/{membership.pk}/"


def leave_url(org):
    return f"/api/organizations/{org.pk}/leave/"


def transfer_url(org):
    return f"/api/organizations/{org.pk}/transfer-ownership/"


# ---------------------------------------------------------------------------
# GET /organizations/{id}/members/
# ---------------------------------------------------------------------------

class MemberListTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        self.admin_m = add_organization_member(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        self.member_m = add_organization_member(organization=self.org, user=self.member)

    def test_member_can_list(self):
        response = auth(self.member).get(members_url(self.org))
        self.assertEqual(response.status_code, 200)

    def test_list_contains_all_active_members(self):
        response = auth(self.member).get(members_url(self.org))
        ids = [m["id"] for m in response.data["results"]]
        owner_m = OrganizationMembership.objects.get(organization=self.org, user=self.owner)
        self.assertIn(str(owner_m.pk), ids)
        self.assertIn(str(self.member_m.pk), ids)

    def test_basic_member_does_not_see_email(self):
        response = auth(self.member).get(members_url(self.org))
        for entry in response.data["results"]:
            self.assertNotIn("email", entry["user"])

    def test_admin_sees_email_joined_at_is_active(self):
        response = auth(self.admin).get(members_url(self.org))
        entry = next(e for e in response.data["results"] if e["id"] == str(self.member_m.pk))
        self.assertIn("email", entry["user"])
        self.assertIn("joined_at", entry)
        self.assertIn("is_active", entry)

    def test_outsider_cannot_list(self):
        self.assertIn(auth(self.outsider).get(members_url(self.org)).status_code, (403, 404))

    def test_unauthenticated_cannot_list(self):
        self.assertEqual(APIClient().get(members_url(self.org)).status_code, 401)

    def test_inactive_member_excluded(self):
        self.member_m.is_active = False
        self.member_m.save()
        response = auth(self.owner).get(members_url(self.org))
        ids = [m["id"] for m in response.data["results"]]
        self.assertNotIn(str(self.member_m.pk), ids)

    def test_cross_org_member_cannot_list(self):
        other_org = make_org("Other", self.outsider)
        self.assertIn(auth(self.outsider).get(members_url(self.org)).status_code, (403, 404))
        _ = other_org


# ---------------------------------------------------------------------------
# POST /organizations/{id}/members/
# ---------------------------------------------------------------------------

class MemberAddTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.new_user = make_user("new@example.com", "new")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        add_organization_member(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        add_organization_member(organization=self.org, user=self.member)

    def test_owner_can_add_member(self):
        response = auth(self.owner).post(
            members_url(self.org), {"user_id": str(self.new_user.pk)}, format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_admin_can_add_member(self):
        response = auth(self.admin).post(
            members_url(self.org), {"user_id": str(self.new_user.pk)}, format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_default_role_is_member(self):
        auth(self.owner).post(members_url(self.org), {"user_id": str(self.new_user.pk)}, format="json")
        m = OrganizationMembership.objects.get(organization=self.org, user=self.new_user)
        self.assertEqual(m.role, OrganizationRole.MEMBER)

    def test_can_add_with_admin_role(self):
        auth(self.owner).post(
            members_url(self.org), {"user_id": str(self.new_user.pk), "role": "ADMIN"}, format="json"
        )
        m = OrganizationMembership.objects.get(organization=self.org, user=self.new_user)
        self.assertEqual(m.role, OrganizationRole.ADMIN)

    def test_owner_role_rejected(self):
        response = auth(self.owner).post(
            members_url(self.org), {"user_id": str(self.new_user.pk), "role": "OWNER"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_duplicate_member_rejected(self):
        response = auth(self.owner).post(
            members_url(self.org), {"user_id": str(self.member.pk)}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_plain_member_cannot_add(self):
        self.assertIn(
            auth(self.member).post(
                members_url(self.org), {"user_id": str(self.new_user.pk)}, format="json"
            ).status_code,
            (403, 404),
        )

    def test_outsider_cannot_add(self):
        self.assertIn(
            auth(self.outsider).post(
                members_url(self.org), {"user_id": str(self.new_user.pk)}, format="json"
            ).status_code,
            (403, 404),
        )

    def test_inactive_user_rejected(self):
        self.new_user.is_active = False
        self.new_user.save()
        response = auth(self.owner).post(
            members_url(self.org), {"user_id": str(self.new_user.pk)}, format="json"
        )
        self.assertEqual(response.status_code, 400)


# ---------------------------------------------------------------------------
# GET /organizations/{id}/members/{membership_id}/
# ---------------------------------------------------------------------------

class MemberDetailTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        self.admin_m = add_organization_member(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        self.member_m = add_organization_member(organization=self.org, user=self.member)

    def test_member_can_retrieve(self):
        self.assertEqual(auth(self.member).get(member_url(self.org, self.member_m)).status_code, 200)

    def test_basic_member_view_excludes_email(self):
        response = auth(self.member).get(member_url(self.org, self.member_m))
        self.assertNotIn("email", response.data["user"])

    def test_admin_view_includes_email(self):
        response = auth(self.admin).get(member_url(self.org, self.member_m))
        self.assertIn("email", response.data["user"])

    def test_outsider_cannot_retrieve(self):
        self.assertIn(
            auth(self.outsider).get(member_url(self.org, self.member_m)).status_code, (403, 404)
        )

    def test_cross_org_membership_id_rejected(self):
        other_org = make_org("Other", self.outsider)
        other_m = add_organization_member(organization=other_org, user=self.member)
        # Use other org's membership ID on this org's URL — must 404
        self.assertEqual(
            auth(self.owner).get(member_url(self.org, other_m)).status_code, 404
        )

    def test_unauthenticated_returns_401(self):
        self.assertEqual(APIClient().get(member_url(self.org, self.member_m)).status_code, 401)


# ---------------------------------------------------------------------------
# PATCH /organizations/{id}/members/{membership_id}/
# ---------------------------------------------------------------------------

class MemberRoleUpdateTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.org = make_org("Acme", self.owner)
        self.admin_m = add_organization_member(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        self.member_m = add_organization_member(organization=self.org, user=self.member)

    def test_owner_can_promote_member(self):
        response = auth(self.owner).patch(
            member_url(self.org, self.member_m), {"role": "ADMIN"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.member_m.refresh_from_db()
        self.assertEqual(self.member_m.role, OrganizationRole.ADMIN)

    def test_admin_can_promote_member(self):
        response = auth(self.admin).patch(
            member_url(self.org, self.member_m), {"role": "ADMIN"}, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_owner_role_cannot_be_assigned(self):
        response = auth(self.owner).patch(
            member_url(self.org, self.member_m), {"role": "OWNER"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_owner_role_cannot_be_changed(self):
        owner_m = OrganizationMembership.objects.get(organization=self.org, user=self.owner)
        response = auth(self.owner).patch(
            member_url(self.org, owner_m), {"role": "ADMIN"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_admin_cannot_change_another_admins_role(self):
        second_admin = make_user("admin2@example.com", "admin2")
        second_admin_m = add_organization_member(organization=self.org, user=second_admin, role=OrganizationRole.ADMIN)
        response = auth(self.admin).patch(
            member_url(self.org, second_admin_m), {"role": "MEMBER"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_plain_member_cannot_change_roles(self):
        self.assertIn(
            auth(self.member).patch(
                member_url(self.org, self.admin_m), {"role": "MEMBER"}, format="json"
            ).status_code,
            (403, 404),
        )

    def test_empty_body_returns_400(self):
        response = auth(self.owner).patch(member_url(self.org, self.member_m), {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("role", response.data)


# ---------------------------------------------------------------------------
# DELETE /organizations/{id}/members/{membership_id}/
# ---------------------------------------------------------------------------

class MemberRemoveTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        self.admin_m = add_organization_member(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        self.member_m = add_organization_member(organization=self.org, user=self.member)

    def test_owner_can_remove_member(self):
        response = auth(self.owner).delete(member_url(self.org, self.member_m))
        self.assertEqual(response.status_code, 204)
        self.member_m.refresh_from_db()
        self.assertFalse(self.member_m.is_active)

    def test_remove_is_soft_delete(self):
        auth(self.owner).delete(member_url(self.org, self.member_m))
        self.assertTrue(OrganizationMembership.objects.filter(pk=self.member_m.pk).exists())

    def test_admin_can_remove_member(self):
        response = auth(self.admin).delete(member_url(self.org, self.member_m))
        self.assertEqual(response.status_code, 204)

    def test_owner_cannot_be_removed(self):
        owner_m = OrganizationMembership.objects.get(organization=self.org, user=self.owner)
        response = auth(self.admin).delete(member_url(self.org, owner_m))
        self.assertIn(response.status_code, (400, 403))

    def test_admin_cannot_remove_another_admin(self):
        second_admin = make_user("admin2@example.com", "admin2")
        second_admin_m = add_organization_member(organization=self.org, user=second_admin, role=OrganizationRole.ADMIN)
        response = auth(self.admin).delete(member_url(self.org, second_admin_m))
        self.assertIn(response.status_code, (400, 403))

    def test_plain_member_cannot_remove(self):
        other = make_user("other@example.com", "other")
        other_m = add_organization_member(organization=self.org, user=other)
        self.assertIn(
            auth(self.member).delete(member_url(self.org, other_m)).status_code, (403, 404)
        )

    def test_nonexistent_membership_returns_404(self):
        fake_url = f"/api/organizations/{self.org.pk}/members/{uuid.uuid4()}/"
        self.assertEqual(auth(self.owner).get(fake_url).status_code, 404)

    def test_unauthenticated_returns_401(self):
        self.assertEqual(APIClient().delete(member_url(self.org, self.member_m)).status_code, 401)


# ---------------------------------------------------------------------------
# POST /organizations/{id}/leave/
# ---------------------------------------------------------------------------

class LeaveOrganizationTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        add_organization_member(organization=self.org, user=self.member)

    def test_member_can_leave(self):
        response = auth(self.member).post(leave_url(self.org))
        self.assertEqual(response.status_code, 204)
        m = OrganizationMembership.objects.get(organization=self.org, user=self.member)
        self.assertFalse(m.is_active)

    def test_leave_is_soft_delete(self):
        auth(self.member).post(leave_url(self.org))
        self.assertTrue(OrganizationMembership.objects.filter(organization=self.org, user=self.member).exists())

    def test_sole_owner_cannot_leave(self):
        response = auth(self.owner).post(leave_url(self.org))
        self.assertEqual(response.status_code, 400)

    def test_owner_can_leave_after_transfer(self):
        second_owner = make_user("owner2@example.com", "owner2")
        m = add_organization_member(organization=self.org, user=second_owner)
        m.role = OrganizationRole.OWNER
        m.save()
        response = auth(self.owner).post(leave_url(self.org))
        self.assertEqual(response.status_code, 204)

    def test_outsider_cannot_leave(self):
        self.assertIn(auth(self.outsider).post(leave_url(self.org)).status_code, (403, 404))

    def test_unauthenticated_returns_401(self):
        self.assertEqual(APIClient().post(leave_url(self.org)).status_code, 401)


# ---------------------------------------------------------------------------
# POST /organizations/{id}/transfer-ownership/
# ---------------------------------------------------------------------------

class TransferOwnershipTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        add_organization_member(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        add_organization_member(organization=self.org, user=self.member)

    def test_owner_can_transfer_to_admin(self):
        response = auth(self.owner).post(
            transfer_url(self.org), {"user_id": str(self.admin.pk)}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            OrganizationMembership.objects.get(organization=self.org, user=self.admin).role,
            OrganizationRole.OWNER,
        )

    def test_previous_owner_becomes_admin(self):
        auth(self.owner).post(transfer_url(self.org), {"user_id": str(self.admin.pk)}, format="json")
        self.assertEqual(
            OrganizationMembership.objects.get(organization=self.org, user=self.owner).role,
            OrganizationRole.ADMIN,
        )

    def test_owner_can_transfer_to_plain_member(self):
        response = auth(self.owner).post(
            transfer_url(self.org), {"user_id": str(self.member.pk)}, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_cannot_transfer_to_outsider(self):
        response = auth(self.owner).post(
            transfer_url(self.org), {"user_id": str(self.outsider.pk)}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_admin_cannot_transfer(self):
        self.assertIn(
            auth(self.admin).post(
                transfer_url(self.org), {"user_id": str(self.member.pk)}, format="json"
            ).status_code,
            (403, 404),
        )

    def test_missing_user_id_returns_400(self):
        response = auth(self.owner).post(transfer_url(self.org), {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_returns_401(self):
        self.assertEqual(
            APIClient().post(transfer_url(self.org), {"user_id": str(self.admin.pk)}, format="json").status_code,
            401,
        )

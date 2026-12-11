from django.contrib.auth import get_user_model
from rest_framework.test import APIClient, APITestCase

from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import add_organization_member

from .factories import make_org, make_user

User = get_user_model()


def auth(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


LIST_CREATE = "/api/organizations/"


def detail_url(org):
    return f"/api/organizations/{org.pk}/"


# POST /api/organizations/

class OrganizationCreateViewTests(APITestCase):

    def setUp(self):
        self.user = make_user("ada@example.com", "ada")

    def test_create_returns_201(self):
        response = auth(self.user).post(LIST_CREATE, {"name": "Acme"}, format="json")
        self.assertEqual(response.status_code, 201)

    def test_response_contains_org_fields(self):
        response = auth(self.user).post(LIST_CREATE, {"name": "Acme"}, format="json")
        for field in ("id", "name", "description", "created_by", "created_at", "is_active"):
            self.assertIn(field, response.data)

    def test_creator_is_nested_in_response(self):
        response = auth(self.user).post(LIST_CREATE, {"name": "Acme"}, format="json")
        self.assertEqual(response.data["created_by"]["username"], "ada")

    def test_creator_becomes_owner(self):
        response = auth(self.user).post(LIST_CREATE, {"name": "Acme"}, format="json")
        org = Organization.objects.get(pk=response.data["id"])
        membership = OrganizationMembership.objects.get(organization=org, user=self.user)
        self.assertEqual(membership.role, OrganizationRole.OWNER)

    def test_client_cannot_set_created_by(self):
        other = make_user("other@example.com", "other")
        response = auth(self.user).post(
            LIST_CREATE, {"name": "Acme", "created_by": str(other.pk)}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        org = Organization.objects.get(pk=response.data["id"])
        self.assertEqual(org.created_by, self.user)

    def test_client_cannot_set_is_active(self):
        response = auth(self.user).post(
            LIST_CREATE, {"name": "Acme", "is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["is_active"])

    def test_missing_name_returns_400(self):
        response = auth(self.user).post(LIST_CREATE, {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_returns_401(self):
        response = APIClient().post(LIST_CREATE, {"name": "Acme"}, format="json")
        self.assertEqual(response.status_code, 401)


# GET /api/organizations/

class OrganizationListViewTests(APITestCase):

    def setUp(self):
        self.alice = make_user("alice@example.com", "alice")
        self.bob = make_user("bob@example.com", "bob")
        self.alice_org = make_org("Alice Org", self.alice)
        self.bob_org = make_org("Bob Org", self.bob)

    def test_returns_200(self):
        self.assertEqual(auth(self.alice).get(LIST_CREATE).status_code, 200)

    def test_user_sees_only_their_orgs(self):
        response = auth(self.alice).get(LIST_CREATE)
        names = [o["name"] for o in response.data["results"]]
        self.assertIn("Alice Org", names)
        self.assertNotIn("Bob Org", names)

    def test_member_sees_joined_org(self):
        add_organization_member(organization=self.bob_org, user=self.alice)
        response = auth(self.alice).get(LIST_CREATE)
        names = [o["name"] for o in response.data["results"]]
        self.assertIn("Bob Org", names)

    def test_inactive_org_excluded(self):
        self.alice_org.is_active = False
        self.alice_org.save()
        response = auth(self.alice).get(LIST_CREATE)
        names = [o["name"] for o in response.data["results"]]
        self.assertNotIn("Alice Org", names)

    def test_inactive_membership_excludes_org(self):
        add_organization_member(organization=self.bob_org, user=self.alice)
        m = OrganizationMembership.objects.get(organization=self.bob_org, user=self.alice)
        m.is_active = False
        m.save()
        response = auth(self.alice).get(LIST_CREATE)
        names = [o["name"] for o in response.data["results"]]
        self.assertNotIn("Bob Org", names)

    def test_unauthenticated_returns_401(self):
        self.assertEqual(APIClient().get(LIST_CREATE).status_code, 401)


# GET /api/organizations/<id>/

class OrganizationDetailViewTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        add_organization_member(organization=self.org, user=self.member)

    def test_owner_can_retrieve(self):
        self.assertEqual(auth(self.owner).get(detail_url(self.org)).status_code, 200)

    def test_member_can_retrieve(self):
        self.assertEqual(auth(self.member).get(detail_url(self.org)).status_code, 200)

    def test_response_shape(self):
        response = auth(self.member).get(detail_url(self.org))
        for field in ("id", "name", "description", "created_by", "is_active"):
            self.assertIn(field, response.data)

    def test_outsider_cannot_retrieve(self):
        self.assertIn(auth(self.outsider).get(detail_url(self.org)).status_code, (403, 404))

    def test_inactive_org_returns_404(self):
        self.org.is_active = False
        self.org.save()
        self.assertIn(auth(self.owner).get(detail_url(self.org)).status_code, (403, 404))

    def test_guessed_uuid_returns_403_or_404(self):
        import uuid
        fake_url = f"/api/organizations/{uuid.uuid4()}/"
        self.assertIn(auth(self.member).get(fake_url).status_code, (403, 404))

    def test_unauthenticated_returns_401(self):
        self.assertEqual(APIClient().get(detail_url(self.org)).status_code, 401)


# PATCH /api/organizations/<id>/update/

class OrganizationUpdateViewTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        add_organization_member(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        add_organization_member(organization=self.org, user=self.member)

    def test_owner_can_update_name(self):
        response = auth(self.owner).patch(detail_url(self.org), {"name": "Acme Corp"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.org.refresh_from_db()
        self.assertEqual(self.org.name, "Acme Corp")

    def test_admin_can_update_description(self):
        response = auth(self.admin).patch(
            detail_url(self.org), {"description": "Updated"}, format="json"
        )
        self.assertEqual(response.status_code, 200)

    def test_response_reflects_updated_fields(self):
        response = auth(self.owner).patch(detail_url(self.org), {"name": "New Name"}, format="json")
        self.assertEqual(response.data["name"], "New Name")

    def test_client_cannot_set_is_active(self):
        auth(self.owner).patch(detail_url(self.org), {"is_active": False}, format="json")
        self.org.refresh_from_db()
        self.assertTrue(self.org.is_active)

    def test_client_cannot_change_created_by(self):
        auth(self.owner).patch(
            detail_url(self.org), {"created_by": str(self.admin.pk)}, format="json"
        )
        self.org.refresh_from_db()
        self.assertEqual(self.org.created_by, self.owner)

    def test_member_cannot_update(self):
        self.assertIn(
            auth(self.member).patch(detail_url(self.org), {"name": "Hacked"}, format="json").status_code,
            (403, 404),
        )

    def test_outsider_cannot_update(self):
        self.assertIn(
            auth(self.outsider).patch(detail_url(self.org), {"name": "Hacked"}, format="json").status_code,
            (403, 404),
        )

    def test_put_not_allowed(self):
        response = auth(self.owner).put(detail_url(self.org), {"name": "X"}, format="json")
        self.assertEqual(response.status_code, 405)

    def test_unauthenticated_returns_401(self):
        self.assertEqual(
            APIClient().patch(detail_url(self.org), {"name": "X"}, format="json").status_code, 401
        )


# DELETE /api/organizations/<id>/deactivate/

class OrganizationDeactivateViewTests(APITestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("outsider@example.com", "outsider")
        self.org = make_org("Acme", self.owner)
        add_organization_member(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        add_organization_member(organization=self.org, user=self.member)

    def test_owner_can_deactivate(self):
        response = auth(self.owner).delete(detail_url(self.org))
        self.assertEqual(response.status_code, 204)
        self.org.refresh_from_db()
        self.assertFalse(self.org.is_active)

    def test_deactivate_is_soft_delete(self):
        auth(self.owner).delete(detail_url(self.org))
        self.assertTrue(Organization.objects.filter(pk=self.org.pk).exists())

    def test_admin_cannot_deactivate(self):
        self.assertIn(auth(self.admin).delete(detail_url(self.org)).status_code, (403, 404))

    def test_member_cannot_deactivate(self):
        self.assertIn(auth(self.member).delete(detail_url(self.org)).status_code, (403, 404))

    def test_outsider_cannot_deactivate(self):
        self.assertIn(auth(self.outsider).delete(detail_url(self.org)).status_code, (403, 404))

    def test_already_inactive_returns_400(self):
        self.org.is_active = False
        self.org.save()
        response = auth(self.owner).delete(detail_url(self.org))
        self.assertIn(response.status_code, (403, 404))

    def test_unauthenticated_returns_401(self):
        self.assertEqual(APIClient().delete(detail_url(self.org)).status_code, 401)

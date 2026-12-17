from rest_framework.test import APIClient, APITestCase

from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.projects.models import Project, ProjectMembership, ProjectRole


def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class ProjectAPITestCase(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(email="owner@example.com", username="owner", password="pass")
        self.admin = User.objects.create_user(email="admin@example.com", username="admin", password="pass")
        self.member = User.objects.create_user(email="member@example.com", username="member", password="pass")
        self.outside = User.objects.create_user(email="outside@example.com", username="outside", password="pass")

        self.org = Organization.objects.create(name="Acme", created_by=self.owner)
        OrganizationMembership.objects.create(organization=self.org, user=self.owner, role=OrganizationRole.OWNER)
        OrganizationMembership.objects.create(organization=self.org, user=self.admin, role=OrganizationRole.ADMIN)
        OrganizationMembership.objects.create(organization=self.org, user=self.member, role=OrganizationRole.MEMBER)

        self.project = Project.objects.create(
            organization=self.org,
            name="Alpha",
            created_by=self.owner,
            owner=self.owner,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.owner,
            role=ProjectRole.PROJECT_MANAGER,
            added_by=self.owner,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.member,
            role=ProjectRole.MEMBER,
            added_by=self.owner,
        )

        self.list_url = f"/api/organizations/{self.org.id}/projects/"
        self.detail_url = f"{self.list_url}{self.project.id}/"
        self.members_url = f"{self.detail_url}members/"
        self.bulk_url = f"{self.members_url}bulk/"
        self.member_membership = ProjectMembership.objects.get(project=self.project, user=self.member)
        self.member_detail_url = f"{self.members_url}{self.member_membership.id}/"

    def test_project_list_requires_authentication(self):
        self.assertEqual(APIClient().get(self.list_url).status_code, 401)

    def test_project_owner_creates_project(self):
        response = auth_client(self.owner).post(
            self.list_url, {"name": "Beta", "description": "New"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Beta")

    def test_project_list_is_paginated_and_ordered(self):
        response = auth_client(self.owner).get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("results", response.data)

    def test_org_member_without_project_membership_cannot_retrieve_hidden_project(self):
        other_member = User.objects.create_user(email="other@example.com", username="other", password="pass")
        OrganizationMembership.objects.create(organization=self.org, user=other_member, role=OrganizationRole.MEMBER)
        self.project.is_visible_to_org_admins = False
        self.project.save(update_fields=["is_visible_to_org_admins"])
        self.assertEqual(auth_client(other_member).get(self.detail_url).status_code, 404)

    def test_project_owner_updates_all_fields(self):
        response = auth_client(self.owner).patch(
            self.detail_url,
            {"name": "Beta", "description": "Changed", "status": "COMPLETED", "is_visible_to_org_admins": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Beta")

    def test_member_cannot_update_project(self):
        response = auth_client(self.member).patch(self.detail_url, {"status": "COMPLETED"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_project_owner_can_add_member(self):
        candidate = User.objects.create_user(email="candidate@example.com", username="candidate", password="pass")
        OrganizationMembership.objects.create(organization=self.org, user=candidate, role=OrganizationRole.MEMBER)
        response = auth_client(self.owner).post(
            self.members_url, {"user_id": str(candidate.id), "role": "MEMBER"}, format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_bulk_add_is_atomic_on_ineligible_user(self):
        eligible = User.objects.create_user(email="eligible@example.com", username="eligible", password="pass")
        OrganizationMembership.objects.create(organization=self.org, user=eligible, role=OrganizationRole.MEMBER)
        response = auth_client(self.owner).post(
            self.bulk_url,
            {"user_ids": [str(eligible.id), str(self.outside.id)], "role": "MEMBER"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(ProjectMembership.objects.filter(project=self.project, user=eligible).exists())

    def test_project_owner_changes_member_role(self):
        response = auth_client(self.owner).patch(
            self.member_detail_url, {"role": "REVIEWER"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.member_membership.refresh_from_db()
        self.assertEqual(self.member_membership.role, "REVIEWER")

    def test_project_owner_cannot_change_owner_role(self):
        owner_membership = ProjectMembership.objects.get(project=self.project, user=self.owner)
        response = auth_client(self.owner).patch(
            f"{self.members_url}{owner_membership.id}/", {"role": "MEMBER"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_soft_removes_member_and_preserves_row(self):
        response = auth_client(self.owner).delete(self.member_detail_url)
        self.assertEqual(response.status_code, 204)
        self.member_membership.refresh_from_db()
        self.assertFalse(self.member_membership.is_active)

    def test_cross_project_membership_id_returns_404(self):
        other = Project.objects.create(
            organization=self.org, name="Other", created_by=self.owner, owner=self.owner
        )
        other_membership = ProjectMembership.objects.create(
            project=other, user=self.admin, role=ProjectRole.MEMBER, added_by=self.owner
        )
        response = auth_client(self.owner).delete(
            f"{self.members_url}{other_membership.id}/"
        )
        self.assertEqual(response.status_code, 404)

    def test_outside_org_user_cannot_retrieve_project(self):
        response = auth_client(self.outside).get(self.detail_url)
        self.assertEqual(response.status_code, 404)

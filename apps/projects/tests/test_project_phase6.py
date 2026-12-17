import threading
import uuid

from django.db import close_old_connections, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.projects.models import Project, ProjectMembership, ProjectRole, ProjectStatus
from apps.projects.services import add_project_member, bulk_add_project_members


def auth_client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class ProjectPhase6ConcurrencyTest(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.owner = User.objects.create_user(
            email="phase6-owner@example.com",
            username="phase6-owner",
            password="pass",
        )
        self.candidate = User.objects.create_user(
            email="phase6-candidate@example.com",
            username="phase6-candidate",
            password="pass",
        )
        self.organization = Organization.objects.create(
            name="Phase 6 Org",
            created_by=self.owner,
        )
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.owner,
            role=OrganizationRole.OWNER,
        )
        OrganizationMembership.objects.create(
            organization=self.organization,
            user=self.candidate,
            role=OrganizationRole.MEMBER,
        )
        self.project = Project.objects.create(
            organization=self.organization,
            name="Phase 6 Project",
            created_by=self.owner,
            owner=self.owner,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.owner,
            role=ProjectRole.PROJECT_MANAGER,
            added_by=self.owner,
        )

    def test_concurrent_single_add_creates_only_one_membership(self):
        barrier = threading.Barrier(2)
        outcomes = []

        def add_from_thread():
            close_old_connections()
            barrier.wait(timeout=5)
            try:
                add_project_member(
                    project=self.project,
                    actor=self.owner,
                    user=self.candidate,
                    role=ProjectRole.MEMBER,
                )
                outcomes.append("success")
            except Exception as exc:
                outcomes.append(type(exc).__name__)
            finally:
                close_old_connections()

        threads = [threading.Thread(target=add_from_thread) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(ProjectMembership.objects.filter(
            project=self.project,
            user=self.candidate,
        ).count(), 1)
        self.assertIn("success", outcomes)

    def test_concurrent_bulk_add_creates_only_one_membership(self):
        barrier = threading.Barrier(2)
        outcomes = []

        def add_from_thread():
            close_old_connections()
            barrier.wait(timeout=5)
            try:
                bulk_add_project_members(
                    project=self.project,
                    actor=self.owner,
                    users=[self.candidate],
                    role=ProjectRole.MEMBER,
                )
                outcomes.append("success")
            except Exception as exc:
                outcomes.append(type(exc).__name__)
            finally:
                close_old_connections()

        threads = [threading.Thread(target=add_from_thread) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)

        self.assertEqual(ProjectMembership.objects.filter(
            project=self.project,
            user=self.candidate,
        ).count(), 1)
        self.assertIn("success", outcomes)

    def test_case_insensitive_name_constraint_and_uuid_foreign_keys(self):
        with self.assertRaises(Exception):
            with transaction.atomic():
                Project.objects.create(
                    organization=self.organization,
                    name="phase 6 project",
                    created_by=self.owner,
                    owner=self.owner,
                )

        invalid_project = Project(
            organization_id=uuid.uuid4(),
            name="Foreign Key Check",
            created_by=self.owner,
            owner=self.owner,
        )
        with self.assertRaises(Exception):
            with transaction.atomic():
                invalid_project.save()


class ProjectPhase6SecurityTest(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.owner = User.objects.create_user(
            email="phase6-security-owner@example.com",
            username="phase6-security-owner",
            password="pass",
        )
        self.admin = User.objects.create_user(
            email="phase6-security-admin@example.com",
            username="phase6-security-admin",
            password="pass",
        )
        self.member = User.objects.create_user(
            email="phase6-security-member@example.com",
            username="phase6-security-member",
            password="pass",
        )
        self.outside = User.objects.create_user(
            email="phase6-security-outside@example.com",
            username="phase6-security-outside",
            password="pass",
        )
        self.org = Organization.objects.create(
            name="Security Org",
            created_by=self.owner,
        )
        OrganizationMembership.objects.create(
            organization=self.org,
            user=self.owner,
            role=OrganizationRole.OWNER,
        )
        OrganizationMembership.objects.create(
            organization=self.org,
            user=self.admin,
            role=OrganizationRole.ADMIN,
        )
        OrganizationMembership.objects.create(
            organization=self.org,
            user=self.member,
            role=OrganizationRole.MEMBER,
        )
        self.project = Project.objects.create(
            organization=self.org,
            name="Security Project",
            created_by=self.owner,
            owner=self.owner,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.owner,
            role=ProjectRole.PROJECT_MANAGER,
            added_by=self.owner,
        )
        self.member_membership = ProjectMembership.objects.create(
            project=self.project,
            user=self.member,
            role=ProjectRole.MEMBER,
            added_by=self.owner,
        )
        self.list_url = f"/api/organizations/{self.org.id}/projects/"
        self.detail_url = f"{self.list_url}{self.project.id}/"
        self.members_url = f"{self.detail_url}members/"
        self.member_detail_url = f"{self.members_url}{self.member_membership.id}/"
        self.bulk_url = f"{self.members_url}bulk/"

    def test_forged_server_fields_are_not_applied(self):
        original_owner = self.project.owner_id
        response = auth_client(self.owner).patch(
            self.detail_url,
            {
                "name": "Safe Rename",
                "organization": str(uuid.uuid4()),
                "owner": str(self.member.id),
                "created_by": str(self.member.id),
                "created_at": "2000-01-01T00:00:00Z",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.project.refresh_from_db()
        self.assertEqual(self.project.owner_id, original_owner)
        self.assertEqual(str(self.project.organization_id), str(self.org.id))

    def test_cross_org_project_id_returns_404(self):
        other_org = Organization.objects.create(
            name="Other Org",
            created_by=self.owner,
        )
        other_project = Project.objects.create(
            organization=other_org,
            name="Other Project",
            created_by=self.owner,
            owner=self.owner,
        )
        url = f"/api/organizations/{self.org.id}/projects/{other_project.id}/"
        response = auth_client(self.owner).get(url)
        self.assertEqual(response.status_code, 404)

    def test_cross_org_membership_id_returns_404(self):
        other_org = Organization.objects.create(
            name="Membership Other Org",
            created_by=self.owner,
        )
        other_project = Project.objects.create(
            organization=other_org,
            name="Membership Other Project",
            created_by=self.owner,
            owner=self.owner,
        )
        other_membership = ProjectMembership.objects.create(
            project=other_project,
            user=self.member,
            role=ProjectRole.MEMBER,
            added_by=self.owner,
        )
        response = auth_client(self.owner).delete(
            f"{self.members_url}{other_membership.id}/"
        )
        self.assertEqual(response.status_code, 404)

    def test_scope_query_parameter_is_restricted_to_supported_values(self):
        response = auth_client(self.owner).get(
            f"{self.list_url}?scope=forged"
        )
        self.assertEqual(response.status_code, 400)

    def test_archived_project_rejects_every_membership_write(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save(update_fields=["status"])

        add_response = auth_client(self.owner).post(
            self.members_url,
            {"user_id": str(self.outside.id), "role": "MEMBER"},
            format="json",
        )
        bulk_response = auth_client(self.owner).post(
            self.bulk_url,
            {"user_ids": [str(self.outside.id)], "role": "MEMBER"},
            format="json",
        )
        role_response = auth_client(self.owner).patch(
            self.member_detail_url,
            {"role": "REVIEWER"},
            format="json",
        )
        remove_response = auth_client(self.owner).delete(
            self.member_detail_url
        )

        self.assertEqual(add_response.status_code, 400)
        self.assertEqual(bulk_response.status_code, 400)
        self.assertEqual(role_response.status_code, 400)
        self.assertEqual(remove_response.status_code, 400)

    def test_inactive_organization_blocks_project_and_membership_writes(self):
        self.org.is_active = False
        self.org.save(update_fields=["is_active"])

        update_response = auth_client(self.owner).patch(
            self.detail_url,
            {"status": "COMPLETED"},
            format="json",
        )
        add_response = auth_client(self.owner).post(
            self.members_url,
            {"user_id": str(self.outside.id), "role": "MEMBER"},
            format="json",
        )

        self.assertIn(update_response.status_code, (403, 404))
        self.assertIn(add_response.status_code, (400, 403, 404))

    def test_delete_soft_deactivates_and_immediately_revokes_access(self):
        response = auth_client(self.owner).delete(self.member_detail_url)
        self.assertEqual(response.status_code, 204)

        self.member_membership.refresh_from_db()
        self.assertFalse(self.member_membership.is_active)
        self.assertEqual(
            auth_client(self.member).get(self.detail_url).status_code,
            404,
        )

    def test_project_list_and_member_directory_do_not_expose_email(self):
        list_response = auth_client(self.owner).get(self.list_url)
        member_response = auth_client(self.owner).get(self.members_url)

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(member_response.status_code, 200)
        serialized = str(list_response.data) + str(member_response.data)
        self.assertNotIn(self.owner.email, serialized)
        self.assertNotIn(self.member.email, serialized)


class ProjectPhase6PerformanceTest(TransactionTestCase):
    reset_sequences = True

    def setUp(self):
        self.owner = User.objects.create_user(
            email="phase6-performance-owner@example.com",
            username="phase6-performance-owner",
            password="pass",
        )
        self.org = Organization.objects.create(
            name="Performance Org",
            created_by=self.owner,
        )
        OrganizationMembership.objects.create(
            organization=self.org,
            user=self.owner,
            role=OrganizationRole.OWNER,
        )

    def test_project_list_queryset_has_bounded_queries(self):
        for index in range(20):
            project = Project.objects.create(
                organization=self.org,
                name=f"Performance Project {index}",
                created_by=self.owner,
                owner=self.owner,
            )
            ProjectMembership.objects.create(
                project=project,
                user=self.owner,
                role=ProjectRole.PROJECT_MANAGER,
                added_by=self.owner,
            )

        list_url = f"/api/organizations/{self.org.id}/projects/"
        client = auth_client(self.owner)
        with CaptureQueriesContext(connection) as queries:
            response = client.get(list_url)
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 8)

    def test_member_directory_queryset_has_bounded_queries(self):
        project = Project.objects.create(
            organization=self.org,
            name="Member Directory Performance",
            created_by=self.owner,
            owner=self.owner,
        )
        ProjectMembership.objects.create(
            project=project,
            user=self.owner,
            role=ProjectRole.PROJECT_MANAGER,
            added_by=self.owner,
        )

        for index in range(10):
            user = User.objects.create_user(
                email=f"phase6-member-{index}@example.com",
                username=f"phase6-member-{index}",
                password="pass",
            )
            OrganizationMembership.objects.create(
                organization=self.org,
                user=user,
                role=OrganizationRole.MEMBER,
            )
            ProjectMembership.objects.create(
                project=project,
                user=user,
                role=ProjectRole.MEMBER,
                added_by=self.owner,
            )

        members_url = (
            f"/api/organizations/{self.org.id}/projects/{project.id}/members/"
        )
        client = auth_client(self.owner)
        with CaptureQueriesContext(connection) as queries:
            response = client.get(members_url)
        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 10)

from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization
from apps.projects.models import Project, ProjectMembership, ProjectRole, ProjectStatus
from apps.projects.serializers import (
    AddProjectMemberSerializer,
    BulkAddProjectMembersSerializer,
    ProjectCreateSerializer,
    ProjectMembershipReadSerializer,
    ProjectMemberUserSerializer,
    ProjectReadSerializer,
    ProjectUpdateSerializer,
    UpdateProjectMemberRoleSerializer,
)


def make_user(email, username=None):
    return User.objects.create_user(
        email=email, password="pass", username=username or email.split("@")[0]
    )


def make_org(name="Org", creator=None):
    return Organization.objects.create(name=name, created_by=creator)


def make_project(org, name="Project", creator=None, owner=None, **kwargs):
    return Project.objects.create(
        organization=org, name=name, created_by=creator, owner=owner, **kwargs
    )


# ---------------------------------------------------------------------------
# ProjectMemberUserSerializer
# ---------------------------------------------------------------------------

class ProjectMemberUserSerializerTest(TestCase):

    def test_exposes_id_and_username_only(self):
        user = make_user("u@example.com")
        data = ProjectMemberUserSerializer(user).data
        self.assertIn("id", data)
        self.assertIn("username", data)
        self.assertNotIn("email", data)


# ---------------------------------------------------------------------------
# ProjectReadSerializer
# ---------------------------------------------------------------------------

class ProjectReadSerializerTest(TestCase):

    def setUp(self):
        self.user = make_user("u@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, creator=self.user, owner=self.user)

    def test_expected_fields_present(self):
        data = ProjectReadSerializer(self.project).data
        for field in ("id", "organization", "name", "description", "status",
                      "is_visible_to_org_admins", "created_by", "owner",
                      "created_at", "updated_at"):
            self.assertIn(field, data)

    def test_created_by_and_owner_are_nested(self):
        data = ProjectReadSerializer(self.project).data
        self.assertIn("username", data["created_by"])
        self.assertIn("username", data["owner"])
        self.assertNotIn("email", data["created_by"])

    def test_all_fields_are_read_only(self):
        # Passing writable data should not affect validated_data
        s = ProjectReadSerializer(self.project, data={"name": "Hacked"})
        s.is_valid()
        self.assertNotIn("name", s.validated_data)


# ---------------------------------------------------------------------------
# ProjectCreateSerializer
# ---------------------------------------------------------------------------

class ProjectCreateSerializerTest(TestCase):

    def setUp(self):
        self.user = make_user("u@example.com")
        self.org = make_org(creator=self.user)

    def _s(self, data):
        return ProjectCreateSerializer(data=data, context={"organization_id": self.org.id})

    def test_valid_name_and_description(self):
        s = self._s({"name": "Alpha", "description": "desc"})
        self.assertTrue(s.is_valid(), s.errors)

    def test_description_defaults_to_empty(self):
        s = self._s({"name": "Alpha"})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["description"], "")

    def test_name_required(self):
        s = self._s({"description": "no name"})
        self.assertFalse(s.is_valid())
        self.assertIn("name", s.errors)

    def test_duplicate_name_rejected(self):
        make_project(self.org, name="Alpha")
        s = self._s({"name": "alpha"})
        self.assertFalse(s.is_valid())
        self.assertIn("name", s.errors)

    def test_same_name_different_org_allowed(self):
        other_org = make_org(name="Other")
        make_project(self.org, name="Alpha")
        s = ProjectCreateSerializer(
            data={"name": "Alpha"}, context={"organization_id": other_org.id}
        )
        self.assertTrue(s.is_valid(), s.errors)

    def test_status_field_not_accepted(self):
        s = self._s({"name": "Alpha", "status": ProjectStatus.COMPLETED})
        s.is_valid()
        self.assertNotIn("status", s.validated_data)

    def test_is_visible_field_not_accepted(self):
        s = self._s({"name": "Alpha", "is_visible_to_org_admins": False})
        s.is_valid()
        self.assertNotIn("is_visible_to_org_admins", s.validated_data)


# ---------------------------------------------------------------------------
# ProjectUpdateSerializer
# ---------------------------------------------------------------------------

class ProjectUpdateSerializerTest(TestCase):

    def setUp(self):
        self.user = make_user("u@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, name="Alpha")

    def _s(self, data):
        return ProjectUpdateSerializer(
            data=data,
            context={"organization_id": self.org.id, "project_id": self.project.id},
        )

    def test_all_four_fields_accepted(self):
        s = self._s({
            "name": "Beta",
            "description": "new",
            "status": ProjectStatus.COMPLETED,
            "is_visible_to_org_admins": False,
        })
        self.assertTrue(s.is_valid(), s.errors)

    def test_partial_subset_valid(self):
        s = self._s({"status": ProjectStatus.ARCHIVED})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertNotIn("name", s.validated_data)

    def test_empty_body_valid(self):
        # Serializer itself allows empty; field-level auth is enforced in services
        s = self._s({})
        self.assertTrue(s.is_valid(), s.errors)

    def test_same_name_on_same_project_allowed(self):
        s = self._s({"name": "Alpha"})
        self.assertTrue(s.is_valid(), s.errors)

    def test_duplicate_name_rejected(self):
        make_project(self.org, name="Beta")
        s = self._s({"name": "beta"})
        self.assertFalse(s.is_valid())
        self.assertIn("name", s.errors)

    def test_invalid_status_rejected(self):
        s = self._s({"status": "INVALID"})
        self.assertFalse(s.is_valid())
        self.assertIn("status", s.errors)

    def test_server_controlled_fields_not_accepted(self):
        s = self._s({"name": "X", "created_by": "someone", "owner": "someone"})
        s.is_valid()
        self.assertNotIn("created_by", s.validated_data)
        self.assertNotIn("owner", s.validated_data)


# ---------------------------------------------------------------------------
# ProjectMembershipReadSerializer
# ---------------------------------------------------------------------------

class ProjectMembershipReadSerializerTest(TestCase):

    def setUp(self):
        self.user = make_user("u@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, creator=self.user, owner=self.user)
        self.membership = ProjectMembership.objects.create(
            project=self.project, user=self.user, role=ProjectRole.PROJECT_MANAGER
        )

    def test_expected_fields(self):
        data = ProjectMembershipReadSerializer(self.membership).data
        for field in ("id", "user", "role", "joined_at"):
            self.assertIn(field, data)

    def test_user_has_no_email(self):
        data = ProjectMembershipReadSerializer(self.membership).data
        self.assertNotIn("email", data["user"])

    def test_all_fields_read_only(self):
        s = ProjectMembershipReadSerializer(self.membership, data={"role": ProjectRole.MEMBER})
        s.is_valid()
        self.assertNotIn("role", s.validated_data)


# ---------------------------------------------------------------------------
# AddProjectMemberSerializer
# ---------------------------------------------------------------------------

class AddProjectMemberSerializerTest(TestCase):

    def setUp(self):
        self.user = make_user("u@example.com")

    def test_valid_with_user_id_only(self):
        s = AddProjectMemberSerializer(data={"user_id": self.user.id})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["role"], ProjectRole.MEMBER)

    def test_explicit_role_accepted(self):
        s = AddProjectMemberSerializer(
            data={"user_id": self.user.id, "role": ProjectRole.REVIEWER}
        )
        self.assertTrue(s.is_valid(), s.errors)

    def test_project_manager_role_accepted_by_serializer(self):
        # Authorization (owner-only) is enforced in services, not here
        s = AddProjectMemberSerializer(
            data={"user_id": self.user.id, "role": ProjectRole.PROJECT_MANAGER}
        )
        self.assertTrue(s.is_valid(), s.errors)

    def test_invalid_role_rejected(self):
        s = AddProjectMemberSerializer(data={"user_id": self.user.id, "role": "INVALID"})
        self.assertFalse(s.is_valid())
        self.assertIn("role", s.errors)

    def test_inactive_user_rejected(self):
        self.user.is_active = False
        self.user.save()
        s = AddProjectMemberSerializer(data={"user_id": self.user.id})
        self.assertFalse(s.is_valid())
        self.assertIn("user_id", s.errors)

    def test_nonexistent_user_rejected(self):
        import uuid
        s = AddProjectMemberSerializer(data={"user_id": uuid.uuid4()})
        self.assertFalse(s.is_valid())
        self.assertIn("user_id", s.errors)


# ---------------------------------------------------------------------------
# BulkAddProjectMembersSerializer
# ---------------------------------------------------------------------------

class BulkAddProjectMembersSerializerTest(TestCase):

    def setUp(self):
        self.u1 = make_user("u1@example.com")
        self.u2 = make_user("u2@example.com")

    def test_valid_input(self):
        s = BulkAddProjectMembersSerializer(data={"user_ids": [self.u1.id, self.u2.id]})
        self.assertTrue(s.is_valid(), s.errors)

    def test_default_role_is_member(self):
        s = BulkAddProjectMembersSerializer(data={"user_ids": [self.u1.id]})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["role"], ProjectRole.MEMBER)

    def test_empty_list_rejected(self):
        s = BulkAddProjectMembersSerializer(data={"user_ids": []})
        self.assertFalse(s.is_valid())
        self.assertIn("user_ids", s.errors)

    def test_oversized_list_rejected(self):
        users = [make_user(f"x{i}@example.com") for i in range(21)]
        s = BulkAddProjectMembersSerializer(data={"user_ids": [u.id for u in users]})
        self.assertFalse(s.is_valid())
        self.assertIn("user_ids", s.errors)

    def test_duplicates_deduplicated(self):
        s = BulkAddProjectMembersSerializer(
            data={"user_ids": [self.u1.id, self.u1.id, self.u2.id]}
        )
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(len(s.validated_data["user_ids"]), 2)

    def test_invalid_role_rejected(self):
        s = BulkAddProjectMembersSerializer(
            data={"user_ids": [self.u1.id], "role": "INVALID"}
        )
        self.assertFalse(s.is_valid())
        self.assertIn("role", s.errors)


# ---------------------------------------------------------------------------
# UpdateProjectMemberRoleSerializer
# ---------------------------------------------------------------------------

class UpdateProjectMemberRoleSerializerTest(TestCase):

    def test_valid_role(self):
        s = UpdateProjectMemberRoleSerializer(data={"role": ProjectRole.REVIEWER})
        self.assertTrue(s.is_valid(), s.errors)

    def test_invalid_role_rejected(self):
        s = UpdateProjectMemberRoleSerializer(data={"role": "INVALID"})
        self.assertFalse(s.is_valid())
        self.assertIn("role", s.errors)

    def test_role_required(self):
        s = UpdateProjectMemberRoleSerializer(data={})
        self.assertFalse(s.is_valid())
        self.assertIn("role", s.errors)

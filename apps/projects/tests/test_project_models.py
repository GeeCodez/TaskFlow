from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization
from apps.projects.models import Project, ProjectMembership, ProjectRole, ProjectStatus


def make_user(email, username=None):
    return User.objects.create_user(email=email, password="pass", username=username or email.split("@")[0])


def make_org(name="Org", creator=None):
    return Organization.objects.create(name=name, created_by=creator)


def make_project(org, name="Project", creator=None, owner=None, **kwargs):
    return Project.objects.create(organization=org, name=name, created_by=creator, owner=owner, **kwargs)


class ProjectModelTest(TestCase):
    def setUp(self):
        self.user = make_user("user@example.com")
        self.org = make_org(creator=self.user)

    def test_defaults(self):
        p = make_project(self.org, creator=self.user, owner=self.user)
        self.assertEqual(p.status, ProjectStatus.ACTIVE)
        self.assertTrue(p.is_visible_to_org_admins)
        self.assertEqual(str(p), p.name)

    def test_owner_and_created_by_are_independent(self):
        other = make_user("other@example.com")
        p = make_project(self.org, creator=self.user, owner=other)
        self.assertEqual(p.created_by, self.user)
        self.assertEqual(p.owner, other)

    def test_case_insensitive_unique_name_per_org(self):
        make_project(self.org, name="Alpha")
        with self.assertRaises(IntegrityError):
            make_project(self.org, name="alpha")

    def test_same_name_allowed_in_different_orgs(self):
        other_org = make_org(name="Other Org")
        make_project(self.org, name="Alpha")
        p2 = make_project(other_org, name="Alpha")
        self.assertEqual(p2.name, "Alpha")

    def test_status_choices(self):
        self.assertIn(ProjectStatus.ACTIVE, ProjectStatus.values)
        self.assertIn(ProjectStatus.COMPLETED, ProjectStatus.values)
        self.assertIn(ProjectStatus.ARCHIVED, ProjectStatus.values)

    def test_developer_role_does_not_exist(self):
        self.assertNotIn("DEVELOPER", ProjectRole.values)

    def test_member_role_exists(self):
        self.assertIn(ProjectRole.MEMBER, ProjectRole.values)


class ProjectMembershipModelTest(TestCase):
    def setUp(self):
        self.user = make_user("user@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, creator=self.user, owner=self.user)

    def test_default_role_is_member(self):
        m = ProjectMembership.objects.create(project=self.project, user=self.user)
        self.assertEqual(m.role, ProjectRole.MEMBER)
        self.assertTrue(m.is_active)

    def test_unique_project_user_constraint(self):
        ProjectMembership.objects.create(project=self.project, user=self.user)
        with self.assertRaises(IntegrityError):
            ProjectMembership.objects.create(project=self.project, user=self.user)

    def test_str(self):
        m = ProjectMembership.objects.create(project=self.project, user=self.user)
        self.assertIn(str(self.user), str(m))
        self.assertIn(str(self.project), str(m))

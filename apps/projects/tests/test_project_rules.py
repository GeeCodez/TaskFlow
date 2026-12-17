from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import create_organization
from apps.projects.models import Project, ProjectMembership, ProjectRole, ProjectStatus
from apps.organizations.utils import get_active_org_membership, require_active_org_member
from apps.projects.exceptions import ProjectValidationError
from apps.projects.rules import (
    can_assign_manager_role,
    can_manage_members,
    can_view_project,
    get_active_project_membership,
    is_project_manager,
    is_project_owner,
)
from apps.projects.services import project_queryset_for_user


def make_user(email):
    return User.objects.create_user(email=email, password="pass", username=email.split("@")[0])


def make_org(name, creator):
    return create_organization(name=name, creator=creator)


def add_org_member(org, user, role=OrganizationRole.MEMBER):
    return OrganizationMembership.objects.create(organization=org, user=user, role=role, is_active=True)


def make_project(org, owner, name="Project"):
    p = Project.objects.create(organization=org, name=name, created_by=owner, owner=owner)
    ProjectMembership.objects.create(project=p, user=owner, role=ProjectRole.PROJECT_MANAGER, added_by=owner)
    return p


def add_project_member(project, user, role=ProjectRole.MEMBER, added_by=None):
    return ProjectMembership.objects.create(project=project, user=user, role=role, added_by=added_by or user)


class GetActiveOrgMembershipTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.org = make_org("Acme", self.owner)

    def test_returns_membership_for_active_member(self):
        self.assertIsNotNone(get_active_org_membership(self.org, self.owner))

    def test_returns_none_for_non_member(self):
        outsider = make_user("out@example.com")
        self.assertIsNone(get_active_org_membership(self.org, outsider))

    def test_returns_none_for_inactive_membership(self):
        user = make_user("u@example.com")
        m = add_org_member(self.org, user)
        m.is_active = False
        m.save()
        self.assertIsNone(get_active_org_membership(self.org, user))

    def test_returns_none_when_org_inactive(self):
        self.org.is_active = False
        self.org.save()
        self.assertIsNone(get_active_org_membership(self.org, self.owner))


class RequireActiveOrgMemberTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.org = make_org("Acme", self.owner)

    def test_passes_for_active_member(self):
        require_active_org_member(self.org, self.owner)  # no exception

    def test_raises_for_non_member(self):
        outsider = make_user("out@example.com")
        with self.assertRaises(ValueError):
            require_active_org_member(self.org, outsider)


class ProjectPredicatesTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.member = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager)
        add_org_member(self.org, self.member)
        self.project = make_project(self.org, self.owner)
        add_project_member(self.project, self.manager, ProjectRole.PROJECT_MANAGER)
        add_project_member(self.project, self.member)

    def test_is_project_owner_true(self):
        self.assertTrue(is_project_owner(self.project, self.owner))

    def test_is_project_owner_false(self):
        self.assertFalse(is_project_owner(self.project, self.manager))

    def test_is_project_manager_true(self):
        self.assertTrue(is_project_manager(self.project, self.manager))

    def test_is_project_manager_false_for_member(self):
        self.assertFalse(is_project_manager(self.project, self.member))

    def test_can_manage_members_owner(self):
        self.assertTrue(can_manage_members(self.project, self.owner))

    def test_can_manage_members_manager(self):
        self.assertTrue(can_manage_members(self.project, self.manager))

    def test_can_manage_members_false_for_member(self):
        self.assertFalse(can_manage_members(self.project, self.member))

    def test_can_assign_manager_role_owner_only(self):
        self.assertTrue(can_assign_manager_role(self.project, self.owner))
        self.assertFalse(can_assign_manager_role(self.project, self.manager))


class CanViewProjectTest(TestCase):

    def setUp(self):
        self.org_owner = make_user("org_owner@example.com")
        self.org_admin = make_user("org_admin@example.com")
        self.org_member = make_user("org_member@example.com")
        self.outsider = make_user("out@example.com")
        self.org = make_org("Acme", self.org_owner)
        add_org_member(self.org, self.org_admin, OrganizationRole.ADMIN)
        add_org_member(self.org, self.org_member)
        self.project_owner = make_user("proj_owner@example.com")
        add_org_member(self.org, self.project_owner)
        self.project = make_project(self.org, self.project_owner)

    def test_org_owner_can_view_any_project(self):
        self.assertTrue(can_view_project(self.project, self.org_owner))

    def test_org_owner_can_view_hidden_project(self):
        self.project.is_visible_to_org_admins = False
        self.project.save()
        self.assertTrue(can_view_project(self.project, self.org_owner))

    def test_project_owner_can_view(self):
        self.assertTrue(can_view_project(self.project, self.project_owner))

    def test_org_admin_can_view_visible_project(self):
        self.assertTrue(can_view_project(self.project, self.org_admin))

    def test_org_admin_cannot_view_hidden_project_without_membership(self):
        self.project.is_visible_to_org_admins = False
        self.project.save()
        self.assertFalse(can_view_project(self.project, self.org_admin))

    def test_org_admin_can_view_hidden_project_as_member(self):
        self.project.is_visible_to_org_admins = False
        self.project.save()
        add_project_member(self.project, self.org_admin)
        self.assertTrue(can_view_project(self.project, self.org_admin))

    def test_org_member_without_project_membership_cannot_view(self):
        self.assertFalse(can_view_project(self.project, self.org_member))

    def test_org_member_with_project_membership_can_view(self):
        add_project_member(self.project, self.org_member)
        self.assertTrue(can_view_project(self.project, self.org_member))

    def test_outsider_cannot_view(self):
        self.assertFalse(can_view_project(self.project, self.outsider))


class ProjectQuerysetTest(TestCase):

    def setUp(self):
        self.org_owner = make_user("org_owner@example.com")
        self.org_admin = make_user("org_admin@example.com")
        self.org_member = make_user("org_member@example.com")
        self.org = make_org("Acme", self.org_owner)
        add_org_member(self.org, self.org_admin, OrganizationRole.ADMIN)
        add_org_member(self.org, self.org_member)

        self.visible = make_project(self.org, self.org_owner, "Visible")
        self.hidden = make_project(self.org, self.org_owner, "Hidden")
        self.hidden.is_visible_to_org_admins = False
        self.hidden.save()

    def test_org_owner_sees_all_projects(self):
        qs = project_queryset_for_user(self.org, self.org_owner)
        self.assertIn(self.visible, qs)
        self.assertIn(self.hidden, qs)

    def test_org_admin_sees_visible_only_without_membership(self):
        qs = project_queryset_for_user(self.org, self.org_admin)
        self.assertIn(self.visible, qs)
        self.assertNotIn(self.hidden, qs)

    def test_org_admin_sees_hidden_when_member(self):
        add_project_member(self.hidden, self.org_admin)
        qs = project_queryset_for_user(self.org, self.org_admin)
        self.assertIn(self.hidden, qs)

    def test_org_member_sees_only_own_memberships(self):
        add_project_member(self.visible, self.org_member)
        qs = project_queryset_for_user(self.org, self.org_member)
        self.assertIn(self.visible, qs)
        self.assertNotIn(self.hidden, qs)

    def test_scope_mine_returns_only_memberships(self):
        add_project_member(self.visible, self.org_admin)
        qs = project_queryset_for_user(self.org, self.org_admin, scope="mine")
        self.assertIn(self.visible, qs)
        self.assertNotIn(self.hidden, qs)

    def test_invalid_scope_raises(self):
        with self.assertRaises(ProjectValidationError):
            project_queryset_for_user(self.org, self.org_owner, scope="bad")

    def test_non_member_gets_empty_queryset(self):
        outsider = make_user("out@example.com")
        qs = project_queryset_for_user(self.org, outsider)
        self.assertEqual(qs.count(), 0)

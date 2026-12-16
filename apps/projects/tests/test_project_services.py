from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import (
    create_organization,
    leave_organization,
    remove_organization_member,
)
from apps.projects.models import Project, ProjectMembership, ProjectRole, ProjectStatus
from apps.projects.services import (
    add_project_member,
    bulk_add_project_members,
    change_project_member_role,
    create_project,
    remove_project_member,
    update_project,
)


def make_user(email):
    return User.objects.create_user(email=email, password="pass", username=email.split("@")[0])


def make_org(name, creator):
    return create_organization(name=name, creator=creator)


def add_org_member(org, user, role=OrganizationRole.MEMBER):
    return OrganizationMembership.objects.create(organization=org, user=user, role=role, is_active=True)


# ---------------------------------------------------------------------------
# create_project
# ---------------------------------------------------------------------------

class CreateProjectServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.admin = make_user("admin@example.com")
        self.member = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.admin, OrganizationRole.ADMIN)
        add_org_member(self.org, self.member)

    def test_org_owner_can_create(self):
        p = create_project(organization=self.org, name="P1", creator=self.owner)
        self.assertIsInstance(p, Project)
        self.assertEqual(p.owner, self.owner)
        self.assertEqual(p.created_by, self.owner)

    def test_org_admin_can_create(self):
        p = create_project(organization=self.org, name="P1", creator=self.admin)
        self.assertEqual(p.owner, self.admin)

    def test_org_member_cannot_create(self):
        with self.assertRaises(ValueError):
            create_project(organization=self.org, name="P1", creator=self.member)

    def test_outsider_cannot_create(self):
        outsider = make_user("out@example.com")
        with self.assertRaises(ValueError):
            create_project(organization=self.org, name="P1", creator=outsider)

    def test_creator_gets_project_manager_membership(self):
        p = create_project(organization=self.org, name="P1", creator=self.owner)
        m = ProjectMembership.objects.get(project=p, user=self.owner)
        self.assertEqual(m.role, ProjectRole.PROJECT_MANAGER)
        self.assertTrue(m.is_active)

    def test_atomic_rollback_on_failure(self):
        # Force a DB error by creating a duplicate name to trigger IntegrityError
        create_project(organization=self.org, name="P1", creator=self.owner)
        with self.assertRaises(Exception):
            create_project(organization=self.org, name="p1", creator=self.admin)
        # Only one project should exist
        self.assertEqual(Project.objects.filter(organization=self.org).count(), 1)

    def test_inactive_org_rejected(self):
        self.org.is_active = False
        self.org.save()
        with self.assertRaises(ValueError):
            create_project(organization=self.org, name="P1", creator=self.owner)


# ---------------------------------------------------------------------------
# update_project
# ---------------------------------------------------------------------------

class UpdateProjectServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager_user = make_user("manager@example.com")
        self.member_user = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager_user)
        add_org_member(self.org, self.member_user)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)
        ProjectMembership.objects.create(
            project=self.project, user=self.manager_user,
            role=ProjectRole.PROJECT_MANAGER, added_by=self.owner
        )
        ProjectMembership.objects.create(
            project=self.project, user=self.member_user,
            role=ProjectRole.MEMBER, added_by=self.owner
        )

    def test_owner_can_update_name(self):
        update_project(project=self.project, actor=self.owner, fields={"name": "New Name"})
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, "New Name")

    def test_owner_can_update_all_fields(self):
        update_project(project=self.project, actor=self.owner, fields={
            "name": "X", "description": "d", "status": ProjectStatus.COMPLETED,
            "is_visible_to_org_admins": False,
        })
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, ProjectStatus.COMPLETED)
        self.assertFalse(self.project.is_visible_to_org_admins)

    def test_manager_can_update_status(self):
        update_project(project=self.project, actor=self.manager_user, fields={"status": ProjectStatus.COMPLETED})
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, ProjectStatus.COMPLETED)

    def test_manager_cannot_update_name(self):
        with self.assertRaises(ValueError):
            update_project(project=self.project, actor=self.manager_user, fields={"name": "X"})

    def test_manager_cannot_update_mixed_fields(self):
        with self.assertRaises(ValueError):
            update_project(project=self.project, actor=self.manager_user, fields={
                "status": ProjectStatus.COMPLETED, "name": "X"
            })

    def test_plain_member_cannot_update(self):
        with self.assertRaises(ValueError):
            update_project(project=self.project, actor=self.member_user, fields={"status": ProjectStatus.COMPLETED})

    def test_empty_fields_is_noop(self):
        update_project(project=self.project, actor=self.owner, fields={})
        self.project.refresh_from_db()
        self.assertEqual(self.project.name, "P1")

    def test_owner_can_archive_project(self):
        update_project(project=self.project, actor=self.owner, fields={"status": ProjectStatus.ARCHIVED})
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, ProjectStatus.ARCHIVED)

    def test_manager_can_archive_project(self):
        update_project(project=self.project, actor=self.manager_user, fields={"status": ProjectStatus.ARCHIVED})
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, ProjectStatus.ARCHIVED)

    def test_only_owner_can_restore_archived_project(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        with self.assertRaises(ValueError):
            update_project(project=self.project, actor=self.manager_user, fields={"status": ProjectStatus.ACTIVE})

    def test_owner_can_restore_archived_project(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        update_project(project=self.project, actor=self.owner, fields={"status": ProjectStatus.ACTIVE})
        self.project.refresh_from_db()
        self.assertEqual(self.project.status, ProjectStatus.ACTIVE)

    def test_archived_project_rejects_non_status_fields(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        with self.assertRaises(ValueError):
            update_project(project=self.project, actor=self.owner, fields={"name": "X"})


# ---------------------------------------------------------------------------
# add_project_member
# ---------------------------------------------------------------------------

class AddProjectMemberServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager_user = make_user("manager@example.com")
        self.new_user = make_user("new@example.com")
        self.outsider = make_user("out@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager_user)
        add_org_member(self.org, self.new_user)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)
        ProjectMembership.objects.create(
            project=self.project, user=self.manager_user,
            role=ProjectRole.PROJECT_MANAGER, added_by=self.owner
        )

    def test_owner_can_add_member(self):
        m = add_project_member(project=self.project, actor=self.owner, user=self.new_user)
        self.assertEqual(m.role, ProjectRole.MEMBER)
        self.assertTrue(m.is_active)

    def test_manager_can_add_member(self):
        m = add_project_member(project=self.project, actor=self.manager_user, user=self.new_user)
        self.assertIsNotNone(m)

    def test_default_role_is_member(self):
        m = add_project_member(project=self.project, actor=self.owner, user=self.new_user)
        self.assertEqual(m.role, ProjectRole.MEMBER)

    def test_owner_can_add_with_manager_role(self):
        m = add_project_member(project=self.project, actor=self.owner, user=self.new_user, role=ProjectRole.PROJECT_MANAGER)
        self.assertEqual(m.role, ProjectRole.PROJECT_MANAGER)

    def test_manager_cannot_add_with_manager_role(self):
        with self.assertRaises(ValueError):
            add_project_member(project=self.project, actor=self.manager_user, user=self.new_user, role=ProjectRole.PROJECT_MANAGER)

    def test_outsider_cannot_be_added(self):
        with self.assertRaises(ValueError):
            add_project_member(project=self.project, actor=self.owner, user=self.outsider)

    def test_reactivates_inactive_membership(self):
        m = add_project_member(project=self.project, actor=self.owner, user=self.new_user)
        m.is_active = False
        m.save()
        reactivated = add_project_member(project=self.project, actor=self.owner, user=self.new_user, role=ProjectRole.REVIEWER)
        self.assertEqual(reactivated.pk, m.pk)
        self.assertTrue(reactivated.is_active)
        self.assertEqual(reactivated.role, ProjectRole.REVIEWER)

    def test_archived_project_rejects_add(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        with self.assertRaises(ValueError):
            add_project_member(project=self.project, actor=self.owner, user=self.new_user)


# ---------------------------------------------------------------------------
# bulk_add_project_members
# ---------------------------------------------------------------------------

class BulkAddProjectMembersServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.u1 = make_user("u1@example.com")
        self.u2 = make_user("u2@example.com")
        self.outsider = make_user("out@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.u1)
        add_org_member(self.org, self.u2)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)

    def test_adds_eligible_users(self):
        result = bulk_add_project_members(project=self.project, actor=self.owner, users=[self.u1, self.u2])
        self.assertEqual(len(result["added"]), 2)
        self.assertEqual(result["reactivated"], [])
        self.assertEqual(result["already_active"], [])

    def test_ineligible_user_fails_atomically(self):
        with self.assertRaises(ValueError):
            bulk_add_project_members(project=self.project, actor=self.owner, users=[self.u1, self.outsider])
        self.assertEqual(ProjectMembership.objects.filter(project=self.project, user=self.u1).count(), 0)

    def test_already_active_reported_correctly(self):
        add_project_member(project=self.project, actor=self.owner, user=self.u1)
        result = bulk_add_project_members(project=self.project, actor=self.owner, users=[self.u1, self.u2])
        self.assertIn(str(self.u1.pk), result["already_active"])
        self.assertIn(str(self.u2.pk), result["added"])

    def test_reactivated_reported_correctly(self):
        m = add_project_member(project=self.project, actor=self.owner, user=self.u1)
        m.is_active = False
        m.save()
        result = bulk_add_project_members(project=self.project, actor=self.owner, users=[self.u1])
        self.assertIn(str(self.u1.pk), result["reactivated"])

    def test_archived_project_rejected(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        with self.assertRaises(ValueError):
            bulk_add_project_members(project=self.project, actor=self.owner, users=[self.u1])


# ---------------------------------------------------------------------------
# change_project_member_role
# ---------------------------------------------------------------------------

class ChangeProjectMemberRoleServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager_user = make_user("manager@example.com")
        self.member_user = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager_user)
        add_org_member(self.org, self.member_user)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)
        self.manager_m = ProjectMembership.objects.create(
            project=self.project, user=self.manager_user,
            role=ProjectRole.PROJECT_MANAGER, added_by=self.owner
        )
        self.member_m = ProjectMembership.objects.create(
            project=self.project, user=self.member_user,
            role=ProjectRole.MEMBER, added_by=self.owner
        )

    def test_owner_can_promote_to_manager(self):
        change_project_member_role(project=self.project, actor=self.owner, membership=self.member_m, new_role=ProjectRole.PROJECT_MANAGER)
        self.member_m.refresh_from_db()
        self.assertEqual(self.member_m.role, ProjectRole.PROJECT_MANAGER)

    def test_manager_can_change_member_to_reviewer(self):
        change_project_member_role(project=self.project, actor=self.manager_user, membership=self.member_m, new_role=ProjectRole.REVIEWER)
        self.member_m.refresh_from_db()
        self.assertEqual(self.member_m.role, ProjectRole.REVIEWER)

    def test_manager_cannot_assign_manager_role(self):
        with self.assertRaises(ValueError):
            change_project_member_role(project=self.project, actor=self.manager_user, membership=self.member_m, new_role=ProjectRole.PROJECT_MANAGER)

    def test_manager_cannot_demote_another_manager(self):
        with self.assertRaises(ValueError):
            change_project_member_role(project=self.project, actor=self.manager_user, membership=self.manager_m, new_role=ProjectRole.MEMBER)

    def test_owner_role_cannot_be_changed(self):
        owner_m = ProjectMembership.objects.get(project=self.project, user=self.owner)
        with self.assertRaises(ValueError):
            change_project_member_role(project=self.project, actor=self.owner, membership=owner_m, new_role=ProjectRole.MEMBER)

    def test_archived_project_rejected(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        with self.assertRaises(ValueError):
            change_project_member_role(project=self.project, actor=self.owner, membership=self.member_m, new_role=ProjectRole.REVIEWER)


# ---------------------------------------------------------------------------
# remove_project_member
# ---------------------------------------------------------------------------

class RemoveProjectMemberServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager_user = make_user("manager@example.com")
        self.member_user = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager_user)
        add_org_member(self.org, self.member_user)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)
        self.manager_m = ProjectMembership.objects.create(
            project=self.project, user=self.manager_user,
            role=ProjectRole.PROJECT_MANAGER, added_by=self.owner
        )
        self.member_m = ProjectMembership.objects.create(
            project=self.project, user=self.member_user,
            role=ProjectRole.MEMBER, added_by=self.owner
        )

    def test_owner_can_remove_member(self):
        remove_project_member(project=self.project, actor=self.owner, membership=self.member_m)
        self.member_m.refresh_from_db()
        self.assertFalse(self.member_m.is_active)

    def test_manager_can_remove_member(self):
        remove_project_member(project=self.project, actor=self.manager_user, membership=self.member_m)
        self.member_m.refresh_from_db()
        self.assertFalse(self.member_m.is_active)

    def test_removal_is_soft_delete(self):
        remove_project_member(project=self.project, actor=self.owner, membership=self.member_m)
        self.assertTrue(ProjectMembership.objects.filter(pk=self.member_m.pk).exists())

    def test_owner_cannot_be_removed(self):
        owner_m = ProjectMembership.objects.get(project=self.project, user=self.owner)
        with self.assertRaises(ValueError):
            remove_project_member(project=self.project, actor=self.owner, membership=owner_m)

    def test_manager_cannot_remove_another_manager(self):
        with self.assertRaises(ValueError):
            remove_project_member(project=self.project, actor=self.manager_user, membership=self.manager_m)

    def test_owner_can_remove_manager(self):
        remove_project_member(project=self.project, actor=self.owner, membership=self.manager_m)
        self.manager_m.refresh_from_db()
        self.assertFalse(self.manager_m.is_active)

    def test_archived_project_rejected(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        with self.assertRaises(ValueError):
            remove_project_member(project=self.project, actor=self.owner, membership=self.member_m)


# ---------------------------------------------------------------------------
# Orphan guard (organization services integration)
# ---------------------------------------------------------------------------

class OrphanGuardTest(TestCase):

    def setUp(self):
        self.org_owner = make_user("org_owner@example.com")
        self.project_owner = make_user("proj_owner@example.com")
        self.org = make_org("Acme", self.org_owner)
        add_org_member(self.org, self.project_owner, OrganizationRole.ADMIN)
        self.project = create_project(organization=self.org, name="P1", creator=self.project_owner)
        self.proj_owner_membership = OrganizationMembership.objects.get(
            organization=self.org, user=self.project_owner
        )

    def test_cannot_remove_org_member_who_owns_active_project(self):
        with self.assertRaises(ValueError):
            remove_organization_member(
                organization=self.org,
                actor=self.org_owner,
                target_membership=self.proj_owner_membership,
            )

    def test_cannot_leave_org_while_owning_active_project(self):
        # Add a second org owner so the leave-org sole-owner check doesn't fire first
        second_owner = make_user("owner2@example.com")
        m = add_org_member(self.org, second_owner, OrganizationRole.OWNER)
        with self.assertRaises(ValueError):
            leave_organization(organization=self.org, user=self.project_owner)

    def test_can_remove_after_project_archived(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        remove_organization_member(
            organization=self.org,
            actor=self.org_owner,
            target_membership=self.proj_owner_membership,
        )
        self.proj_owner_membership.refresh_from_db()
        self.assertFalse(self.proj_owner_membership.is_active)

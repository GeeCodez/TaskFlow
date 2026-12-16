from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import (
    create_organization,
    leave_organization,
    remove_organization_member,
)
from apps.projects.exceptions import ProjectNotFound, ProjectPermissionDenied, ProjectValidationError
from apps.projects.models import Project, ProjectMembership, ProjectRole, ProjectStatus
from apps.projects.services import (
    MAX_BULK_ADD_MEMBERS,
    add_project_member,
    bulk_add_project_members,
    change_project_member_role,
    create_project,
    get_project_detail,
    list_project_members,
    list_projects,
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
        with self.assertRaises(ProjectPermissionDenied):
            create_project(organization=self.org, name="P1", creator=self.member)

    def test_outsider_cannot_create(self):
        outsider = make_user("out@example.com")
        with self.assertRaises(ProjectPermissionDenied):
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
        with self.assertRaises(Exception):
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
        with self.assertRaises(ProjectPermissionDenied):
            update_project(project=self.project, actor=self.manager_user, fields={"name": "X"})

    def test_manager_cannot_update_mixed_fields(self):
        with self.assertRaises(ProjectPermissionDenied):
            update_project(project=self.project, actor=self.manager_user, fields={
                "status": ProjectStatus.COMPLETED, "name": "X"
            })

    def test_plain_member_cannot_update(self):
        with self.assertRaises(ProjectPermissionDenied):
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
        with self.assertRaises(ProjectPermissionDenied):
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
        with self.assertRaises(ProjectValidationError):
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
        with self.assertRaises(ProjectPermissionDenied):
            add_project_member(project=self.project, actor=self.manager_user, user=self.new_user, role=ProjectRole.PROJECT_MANAGER)

    def test_outsider_cannot_be_added(self):
        with self.assertRaises(Exception):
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
        with self.assertRaises(ProjectValidationError):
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
        with self.assertRaises(ProjectValidationError):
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
        with self.assertRaises(ProjectValidationError):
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
        with self.assertRaises(ProjectPermissionDenied):
            change_project_member_role(project=self.project, actor=self.manager_user, membership=self.member_m, new_role=ProjectRole.PROJECT_MANAGER)

    def test_manager_cannot_demote_another_manager(self):
        with self.assertRaises(ProjectPermissionDenied):
            change_project_member_role(project=self.project, actor=self.manager_user, membership=self.manager_m, new_role=ProjectRole.MEMBER)

    def test_owner_role_cannot_be_changed(self):
        owner_m = ProjectMembership.objects.get(project=self.project, user=self.owner)
        with self.assertRaises(ProjectPermissionDenied):
            change_project_member_role(project=self.project, actor=self.owner, membership=owner_m, new_role=ProjectRole.MEMBER)

    def test_archived_project_rejected(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        with self.assertRaises(ProjectValidationError):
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
        with self.assertRaises(ProjectPermissionDenied):
            remove_project_member(project=self.project, actor=self.owner, membership=owner_m)

    def test_manager_cannot_remove_another_manager(self):
        with self.assertRaises(ProjectPermissionDenied):
            remove_project_member(project=self.project, actor=self.manager_user, membership=self.manager_m)

    def test_owner_can_remove_manager(self):
        remove_project_member(project=self.project, actor=self.owner, membership=self.manager_m)
        self.manager_m.refresh_from_db()
        self.assertFalse(self.manager_m.is_active)

    def test_archived_project_rejected(self):
        self.project.status = ProjectStatus.ARCHIVED
        self.project.save()
        with self.assertRaises(ProjectValidationError):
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


# ---------------------------------------------------------------------------
# get_project_detail
# ---------------------------------------------------------------------------

class GetProjectDetailServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.member = make_user("member@example.com")
        self.outsider = make_user("out@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.member)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)
        add_project_member(project=self.project, actor=self.owner, user=self.member)

    def test_owner_can_retrieve(self):
        p = get_project_detail(project=self.project, actor=self.owner)
        self.assertEqual(p, self.project)

    def test_member_can_retrieve(self):
        p = get_project_detail(project=self.project, actor=self.member)
        self.assertEqual(p, self.project)

    def test_outsider_gets_not_found(self):
        with self.assertRaises(ProjectNotFound):
            get_project_detail(project=self.project, actor=self.outsider)

    def test_hidden_project_not_found_for_org_admin_without_membership(self):
        admin = make_user("admin@example.com")
        add_org_member(self.org, admin, OrganizationRole.ADMIN)
        self.project.is_visible_to_org_admins = False
        self.project.save()
        with self.assertRaises(ProjectNotFound):
            get_project_detail(project=self.project, actor=admin)


# ---------------------------------------------------------------------------
# list_projects
# ---------------------------------------------------------------------------

class ListProjectsServiceTest(TestCase):

    def setUp(self):
        self.org_owner = make_user("org_owner@example.com")
        self.org_admin = make_user("org_admin@example.com")
        self.org_member = make_user("org_member@example.com")
        self.org = make_org("Acme", self.org_owner)
        add_org_member(self.org, self.org_admin, OrganizationRole.ADMIN)
        add_org_member(self.org, self.org_member)
        self.visible = create_project(organization=self.org, name="Visible", creator=self.org_owner)
        self.hidden = create_project(organization=self.org, name="Hidden", creator=self.org_owner)
        self.hidden.is_visible_to_org_admins = False
        self.hidden.save()

    def test_org_owner_sees_all(self):
        qs = list_projects(organization=self.org, actor=self.org_owner)
        self.assertIn(self.visible, qs)
        self.assertIn(self.hidden, qs)

    def test_org_admin_sees_visible_only(self):
        qs = list_projects(organization=self.org, actor=self.org_admin)
        self.assertIn(self.visible, qs)
        self.assertNotIn(self.hidden, qs)

    def test_scope_mine_returns_only_memberships(self):
        qs = list_projects(organization=self.org, actor=self.org_owner, scope="mine")
        self.assertIn(self.visible, qs)
        self.assertIn(self.hidden, qs)
        # org_member has no memberships
        qs2 = list_projects(organization=self.org, actor=self.org_member, scope="mine")
        self.assertEqual(qs2.count(), 0)

    def test_invalid_scope_raises_validation_error(self):
        with self.assertRaises(ProjectValidationError):
            list_projects(organization=self.org, actor=self.org_owner, scope="bad")


# ---------------------------------------------------------------------------
# list_project_members
# ---------------------------------------------------------------------------

class ListProjectMembersServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.member = make_user("member@example.com")
        self.outsider = make_user("out@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.member)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)
        add_project_member(project=self.project, actor=self.owner, user=self.member)

    def test_owner_can_list_members(self):
        qs = list_project_members(project=self.project, actor=self.owner)
        users = [m.user for m in qs]
        self.assertIn(self.owner, users)
        self.assertIn(self.member, users)

    def test_outsider_gets_not_found(self):
        with self.assertRaises(ProjectNotFound):
            list_project_members(project=self.project, actor=self.outsider)

    def test_inactive_members_excluded(self):
        extra = make_user("x@example.com")
        add_org_member(self.org, extra)
        m = add_project_member(project=self.project, actor=self.owner, user=extra)
        m.is_active = False
        m.save()
        qs = list_project_members(project=self.project, actor=self.owner)
        self.assertNotIn(m, qs)


# ---------------------------------------------------------------------------
# bulk_add — deduplication and batch size at service layer
# ---------------------------------------------------------------------------

class BulkAddServiceLayerConstraintsTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.org = make_org("Acme", self.owner)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)
        self.users = []
        for i in range(3):
            u = make_user(f"u{i}@example.com")
            add_org_member(self.org, u)
            self.users.append(u)

    def test_duplicate_users_deduped_at_service_layer(self):
        u = self.users[0]
        result = bulk_add_project_members(
            project=self.project, actor=self.owner, users=[u, u, u]
        )
        self.assertEqual(len(result["added"]), 1)
        self.assertEqual(ProjectMembership.objects.filter(project=self.project, user=u).count(), 1)

    def test_oversized_batch_raises_validation_error(self):
        extra_users = []
        for i in range(MAX_BULK_ADD_MEMBERS + 1):
            u = make_user(f"extra{i}@example.com")
            add_org_member(self.org, u)
            extra_users.append(u)
        with self.assertRaises(ProjectValidationError):
            bulk_add_project_members(project=self.project, actor=self.owner, users=extra_users)

    def test_empty_batch_raises_validation_error(self):
        with self.assertRaises(ProjectValidationError):
            bulk_add_project_members(project=self.project, actor=self.owner, users=[])


# ---------------------------------------------------------------------------
# add_project_member — role_was_ignored signal
# ---------------------------------------------------------------------------

class AddProjectMemberRoleIgnoredTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.user = make_user("u@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.user)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)

    def test_role_was_ignored_false_on_new_member(self):
        m = add_project_member(project=self.project, actor=self.owner, user=self.user)
        self.assertFalse(m.role_was_ignored)

    def test_role_was_ignored_true_when_already_active_with_different_role(self):
        add_project_member(project=self.project, actor=self.owner, user=self.user, role=ProjectRole.MEMBER)
        m = add_project_member(project=self.project, actor=self.owner, user=self.user, role=ProjectRole.REVIEWER)
        self.assertTrue(m.role_was_ignored)

    def test_role_was_ignored_false_when_already_active_same_role(self):
        add_project_member(project=self.project, actor=self.owner, user=self.user, role=ProjectRole.MEMBER)
        m = add_project_member(project=self.project, actor=self.owner, user=self.user, role=ProjectRole.MEMBER)
        self.assertFalse(m.role_was_ignored)


# ---------------------------------------------------------------------------
# Cross-project membership guard
# ---------------------------------------------------------------------------

class CrossProjectMembershipGuardTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.user = make_user("u@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.user)
        self.project_a = create_project(organization=self.org, name="A", creator=self.owner)
        self.project_b = create_project(organization=self.org, name="B", creator=self.owner)
        self.membership_b = add_project_member(
            project=self.project_b, actor=self.owner, user=self.user
        )

    def test_change_role_rejects_foreign_membership(self):
        with self.assertRaises(ProjectValidationError):
            change_project_member_role(
                project=self.project_a,
                actor=self.owner,
                membership=self.membership_b,
                new_role=ProjectRole.REVIEWER,
            )

    def test_remove_rejects_foreign_membership(self):
        with self.assertRaises(ProjectValidationError):
            remove_project_member(
                project=self.project_a,
                actor=self.owner,
                membership=self.membership_b,
            )


# ---------------------------------------------------------------------------
# Inactive org blocks all writes
# ---------------------------------------------------------------------------

class InactiveOrgWriteBlockTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.user = make_user("u@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.user)
        self.project = create_project(organization=self.org, name="P1", creator=self.owner)
        self.membership = add_project_member(project=self.project, actor=self.owner, user=self.user)
        self.org.is_active = False
        self.org.save()

    def test_update_project_blocked(self):
        with self.assertRaises(Exception):
            update_project(project=self.project, actor=self.owner, fields={"name": "X"})

    def test_add_member_blocked(self):
        with self.assertRaises(Exception):
            add_project_member(project=self.project, actor=self.owner, user=self.user)

    def test_change_role_blocked(self):
        with self.assertRaises(Exception):
            change_project_member_role(
                project=self.project, actor=self.owner,
                membership=self.membership, new_role=ProjectRole.REVIEWER
            )

    def test_remove_member_blocked(self):
        with self.assertRaises(Exception):
            remove_project_member(project=self.project, actor=self.owner, membership=self.membership)

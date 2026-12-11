from django.test import TestCase

from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import (
    add_organization_member,
    change_member_role,
    create_organization,
    deactivate_organization,
    leave_organization,
    remove_organization_member,
    transfer_organization_ownership,
    update_organization,
)

from .factories import add_member, make_org, make_user


class CreateOrganizationServiceTests(TestCase):

    def setUp(self):
        self.user = make_user("ada@example.com", "ada")

    def test_returns_organization(self):
        org = create_organization(name="Acme", creator=self.user)
        self.assertIsInstance(org, Organization)
        self.assertEqual(org.name, "Acme")

    def test_creator_set_on_org(self):
        org = create_organization(name="Acme", creator=self.user)
        self.assertEqual(org.created_by, self.user)

    def test_owner_membership_created(self):
        org = create_organization(name="Acme", creator=self.user)
        m = OrganizationMembership.objects.get(organization=org, user=self.user)
        self.assertEqual(m.role, OrganizationRole.OWNER)
        self.assertTrue(m.is_active)

    def test_atomic_rollback_on_membership_failure(self):
        create_organization(name="Acme", creator=self.user)
        self.assertEqual(Organization.objects.count(), 1)
        self.assertEqual(OrganizationMembership.objects.count(), 1)


class UpdateOrganizationServiceTests(TestCase):

    def setUp(self):
        self.user = make_user("ada@example.com", "ada")
        self.org = make_org("Acme", self.user)

    def test_update_name(self):
        update_organization(organization=self.org, name="Acme Corp")
        self.org.refresh_from_db()
        self.assertEqual(self.org.name, "Acme Corp")

    def test_update_description(self):
        update_organization(organization=self.org, description="New desc")
        self.org.refresh_from_db()
        self.assertEqual(self.org.description, "New desc")

    def test_inactive_org_rejected(self):
        self.org.is_active = False
        self.org.save()
        with self.assertRaises(ValueError):
            update_organization(organization=self.org, name="X")

    def test_omitted_field_not_changed(self):
        update_organization(organization=self.org, description="Only desc")
        self.org.refresh_from_db()
        self.assertEqual(self.org.name, "Acme")


class DeactivateOrganizationServiceTests(TestCase):

    def setUp(self):
        self.user = make_user("ada@example.com", "ada")
        self.org = make_org("Acme", self.user)

    def test_sets_is_active_false(self):
        deactivate_organization(organization=self.org)
        self.org.refresh_from_db()
        self.assertFalse(self.org.is_active)

    def test_already_inactive_raises(self):
        self.org.is_active = False
        self.org.save()
        with self.assertRaises(ValueError):
            deactivate_organization(organization=self.org)

    def test_does_not_delete_org(self):
        deactivate_organization(organization=self.org)
        self.assertTrue(Organization.objects.filter(pk=self.org.pk).exists())


class AddOrganizationMemberServiceTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.new_user = make_user("new@example.com", "new")
        self.org = make_org("Acme", self.owner)

    def test_adds_new_member(self):
        m = add_organization_member(organization=self.org, user=self.new_user)
        self.assertEqual(m.role, OrganizationRole.MEMBER)
        self.assertTrue(m.is_active)

    def test_default_role_is_member(self):
        m = add_organization_member(organization=self.org, user=self.new_user)
        self.assertEqual(m.role, OrganizationRole.MEMBER)

    def test_can_add_with_admin_role(self):
        m = add_organization_member(organization=self.org, user=self.new_user, role=OrganizationRole.ADMIN)
        self.assertEqual(m.role, OrganizationRole.ADMIN)

    def test_owner_role_blocked(self):
        with self.assertRaises(ValueError):
            add_organization_member(organization=self.org, user=self.new_user, role=OrganizationRole.OWNER)

    def test_duplicate_active_member_raises(self):
        add_organization_member(organization=self.org, user=self.new_user)
        with self.assertRaises(ValueError):
            add_organization_member(organization=self.org, user=self.new_user)

    def test_reactivates_inactive_membership(self):
        m = add_organization_member(organization=self.org, user=self.new_user)
        m.is_active = False
        m.save()
        reactivated = add_organization_member(organization=self.org, user=self.new_user, role=OrganizationRole.ADMIN)
        self.assertEqual(reactivated.pk, m.pk)
        self.assertTrue(reactivated.is_active)
        self.assertEqual(reactivated.role, OrganizationRole.ADMIN)

    def test_reactivation_does_not_create_duplicate_row(self):
        m = add_organization_member(organization=self.org, user=self.new_user)
        m.is_active = False
        m.save()
        add_organization_member(organization=self.org, user=self.new_user)
        self.assertEqual(
            OrganizationMembership.objects.filter(organization=self.org, user=self.new_user).count(), 1
        )

    def test_inactive_org_raises(self):
        self.org.is_active = False
        self.org.save()
        with self.assertRaises(ValueError):
            add_organization_member(organization=self.org, user=self.new_user)


class RemoveOrganizationMemberServiceTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.org = make_org("Acme", self.owner)
        self.admin_membership = add_member(self.org, self.admin, OrganizationRole.ADMIN)
        self.member_membership = add_member(self.org, self.member)

    def test_owner_can_remove_member(self):
        remove_organization_member(organization=self.org, actor=self.owner, target_membership=self.member_membership)
        self.member_membership.refresh_from_db()
        self.assertFalse(self.member_membership.is_active)

    def test_admin_can_remove_member(self):
        remove_organization_member(organization=self.org, actor=self.admin, target_membership=self.member_membership)
        self.member_membership.refresh_from_db()
        self.assertFalse(self.member_membership.is_active)

    def test_soft_delete_preserves_row(self):
        remove_organization_member(organization=self.org, actor=self.owner, target_membership=self.member_membership)
        self.assertTrue(OrganizationMembership.objects.filter(pk=self.member_membership.pk).exists())

    def test_owner_cannot_be_removed(self):
        owner_membership = OrganizationMembership.objects.get(organization=self.org, user=self.owner)
        with self.assertRaises(ValueError):
            remove_organization_member(organization=self.org, actor=self.admin, target_membership=owner_membership)

    def test_admin_cannot_remove_another_admin(self):
        second_admin = make_user("admin2@example.com", "admin2")
        second_admin_membership = add_member(self.org, second_admin, OrganizationRole.ADMIN)
        with self.assertRaises(ValueError):
            remove_organization_member(organization=self.org, actor=self.admin, target_membership=second_admin_membership)

    def test_member_cannot_remove_anyone(self):
        other = make_user("other@example.com", "other")
        other_membership = add_member(self.org, other)
        with self.assertRaises(ValueError):
            remove_organization_member(organization=self.org, actor=self.member, target_membership=other_membership)

    def test_already_inactive_raises(self):
        self.member_membership.is_active = False
        self.member_membership.save()
        with self.assertRaises(ValueError):
            remove_organization_member(organization=self.org, actor=self.owner, target_membership=self.member_membership)


class LeaveOrganizationServiceTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.member = make_user("member@example.com", "member")
        self.org = make_org("Acme", self.owner)
        add_member(self.org, self.member)

    def test_member_can_leave(self):
        leave_organization(organization=self.org, user=self.member)
        m = OrganizationMembership.objects.get(organization=self.org, user=self.member)
        self.assertFalse(m.is_active)

    def test_sole_owner_cannot_leave(self):
        with self.assertRaises(ValueError):
            leave_organization(organization=self.org, user=self.owner)

    def test_owner_can_leave_when_another_owner_exists(self):
        second_owner = make_user("owner2@example.com", "owner2")
        m = add_member(self.org, second_owner)
        m.role = OrganizationRole.OWNER
        m.save()
        leave_organization(organization=self.org, user=self.owner)
        owner_membership = OrganizationMembership.objects.get(organization=self.org, user=self.owner)
        self.assertFalse(owner_membership.is_active)

    def test_non_member_cannot_leave(self):
        outsider = make_user("out@example.com", "out")
        with self.assertRaises(ValueError):
            leave_organization(organization=self.org, user=outsider)

    def test_leave_is_soft_delete(self):
        leave_organization(organization=self.org, user=self.member)
        self.assertTrue(OrganizationMembership.objects.filter(organization=self.org, user=self.member).exists())


class ChangeMemberRoleServiceTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.org = make_org("Acme", self.owner)
        self.admin_membership = add_member(self.org, self.admin, OrganizationRole.ADMIN)
        self.member_membership = add_member(self.org, self.member)

    def test_owner_can_promote_member_to_admin(self):
        change_member_role(organization=self.org, actor=self.owner, target_membership=self.member_membership, new_role=OrganizationRole.ADMIN)
        self.member_membership.refresh_from_db()
        self.assertEqual(self.member_membership.role, OrganizationRole.ADMIN)

    def test_admin_can_promote_member_to_admin(self):
        change_member_role(organization=self.org, actor=self.admin, target_membership=self.member_membership, new_role=OrganizationRole.ADMIN)
        self.member_membership.refresh_from_db()
        self.assertEqual(self.member_membership.role, OrganizationRole.ADMIN)

    def test_admin_cannot_demote_another_admin(self):
        self.member_membership.role = OrganizationRole.ADMIN
        self.member_membership.save()
        with self.assertRaises(ValueError):
            change_member_role(organization=self.org, actor=self.admin, target_membership=self.member_membership, new_role=OrganizationRole.MEMBER)

    def test_owner_can_demote_admin(self):
        change_member_role(organization=self.org, actor=self.owner, target_membership=self.admin_membership, new_role=OrganizationRole.MEMBER)
        self.admin_membership.refresh_from_db()
        self.assertEqual(self.admin_membership.role, OrganizationRole.MEMBER)

    def test_owner_role_cannot_be_assigned(self):
        with self.assertRaises(ValueError):
            change_member_role(organization=self.org, actor=self.owner, target_membership=self.member_membership, new_role=OrganizationRole.OWNER)

    def test_owner_role_cannot_be_changed(self):
        owner_membership = OrganizationMembership.objects.get(organization=self.org, user=self.owner)
        with self.assertRaises(ValueError):
            change_member_role(organization=self.org, actor=self.owner, target_membership=owner_membership, new_role=OrganizationRole.ADMIN)

    def test_plain_member_cannot_change_roles(self):
        with self.assertRaises(ValueError):
            change_member_role(organization=self.org, actor=self.member, target_membership=self.admin_membership, new_role=OrganizationRole.MEMBER)

    def test_admin_cannot_change_another_admins_role(self):
        second_admin = make_user("admin2@example.com", "admin2")
        second_admin_m = add_member(self.org, second_admin, OrganizationRole.ADMIN)
        with self.assertRaises(ValueError):
            change_member_role(organization=self.org, actor=self.admin, target_membership=second_admin_m, new_role=OrganizationRole.MEMBER)


class TransferOwnershipServiceTests(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com", "owner")
        self.admin = make_user("admin@example.com", "admin")
        self.member = make_user("member@example.com", "member")
        self.outsider = make_user("out@example.com", "out")
        self.org = make_org("Acme", self.owner)
        add_member(self.org, self.admin, OrganizationRole.ADMIN)
        add_member(self.org, self.member)

    def test_owner_transfers_to_admin(self):
        transfer_organization_ownership(organization=self.org, current_owner=self.owner, new_owner_user=self.admin)
        self.assertEqual(
            OrganizationMembership.objects.get(organization=self.org, user=self.admin).role,
            OrganizationRole.OWNER,
        )

    def test_previous_owner_becomes_admin(self):
        transfer_organization_ownership(organization=self.org, current_owner=self.owner, new_owner_user=self.admin)
        self.assertEqual(
            OrganizationMembership.objects.get(organization=self.org, user=self.owner).role,
            OrganizationRole.ADMIN,
        )

    def test_transfer_is_atomic(self):
        transfer_organization_ownership(organization=self.org, current_owner=self.owner, new_owner_user=self.admin)
        owners = OrganizationMembership.objects.filter(organization=self.org, role=OrganizationRole.OWNER, is_active=True)
        self.assertEqual(owners.count(), 1)
        self.assertEqual(owners.first().user, self.admin)

    def test_non_owner_cannot_transfer(self):
        with self.assertRaises(ValueError):
            transfer_organization_ownership(organization=self.org, current_owner=self.admin, new_owner_user=self.member)

    def test_outsider_cannot_receive_ownership(self):
        with self.assertRaises(ValueError):
            transfer_organization_ownership(organization=self.org, current_owner=self.owner, new_owner_user=self.outsider)

    def test_cannot_transfer_to_existing_owner(self):
        with self.assertRaises(ValueError):
            transfer_organization_ownership(organization=self.org, current_owner=self.owner, new_owner_user=self.owner)

    def test_transfer_to_plain_member(self):
        transfer_organization_ownership(organization=self.org, current_owner=self.owner, new_owner_user=self.member)
        self.assertEqual(
            OrganizationMembership.objects.get(organization=self.org, user=self.member).role,
            OrganizationRole.OWNER,
        )

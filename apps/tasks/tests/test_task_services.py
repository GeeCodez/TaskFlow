from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import create_organization
from apps.projects.models import Project, ProjectMembership, ProjectRole
from apps.projects.services import create_project
from apps.tasks.exceptions import TaskNotFound, TaskPermissionDenied, TaskValidationError
from apps.tasks.models import Task, TaskAssignment, TaskSubmission, TaskPriority, TaskStatus, SubmissionStatus
from apps.tasks.services import (
    assign_collaborator,
    delete_task,
    get_task_detail,
    remove_collaborator,
    review_task,
    submit_task,
    task_queryset_for_user,
    update_task,
)
from apps.tasks.rules import is_active_assignee, is_task_completed


def make_user(email):
    return User.objects.create_user(email=email, password="pass", username=email.split("@")[0])


def make_org(name, creator):
    return create_organization(name=name, creator=creator)


def add_org_member(org, user, role=OrganizationRole.MEMBER):
    return OrganizationMembership.objects.create(organization=org, user=user, role=role, is_active=True)


def make_project(org, creator):
    return create_project(organization=org, name="Project", creator=creator)


def make_task(project, creator, **kwargs):
    return Task.objects.create(project=project, title="Task", created_by=creator, **kwargs)


# ---------------------------------------------------------------------------
# get_task_detail
# ---------------------------------------------------------------------------

class GetTaskDetailServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.member = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.member)
        self.project = make_project(self.org, self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.member, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, self.owner)

    def test_active_member_can_view(self):
        task = get_task_detail(task=self.task, actor=self.member)
        self.assertEqual(task.id, self.task.id)

    def test_non_member_cannot_view(self):
        outsider = make_user("out@example.com")
        with self.assertRaises(TaskNotFound):
            get_task_detail(task=self.task, actor=outsider)

    def test_inactive_member_cannot_view(self):
        membership = ProjectMembership.objects.get(project=self.project, user=self.member)
        membership.is_active = False
        membership.save()
        with self.assertRaises(TaskNotFound):
            get_task_detail(task=self.task, actor=self.member)


# ---------------------------------------------------------------------------
# task_queryset_for_user
# ---------------------------------------------------------------------------

class TaskQuerysetForUserServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.member = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.member)
        self.project = make_project(self.org, self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.member, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, self.owner)

    def test_active_member_gets_queryset(self):
        qs = task_queryset_for_user(project=self.project, user=self.member)
        self.assertEqual(qs.count(), 1)

    def test_non_member_gets_empty_queryset(self):
        outsider = make_user("out@example.com")
        qs = task_queryset_for_user(project=self.project, user=outsider)
        self.assertEqual(qs.count(), 0)


# ---------------------------------------------------------------------------
# update_task
# ---------------------------------------------------------------------------

class UpdateTaskServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.member = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager)
        add_org_member(self.org, self.member)
        self.project = make_project(self.org, self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.manager, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.member, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, self.owner)

    def test_manager_can_update(self):
        task = update_task(task=self.task, actor=self.manager, fields={"title": "New Title"})
        self.assertEqual(task.title, "New Title")

    def test_member_cannot_update(self):
        with self.assertRaises(TaskPermissionDenied):
            update_task(task=self.task, actor=self.member, fields={"title": "New Title"})

    def test_non_member_cannot_update(self):
        outsider = make_user("out@example.com")
        with self.assertRaises(TaskNotFound):
            update_task(task=self.task, actor=outsider, fields={"title": "New Title"})

    def test_completed_task_cannot_be_updated(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            update_task(task=self.task, actor=self.manager, fields={"title": "New Title"})

    def test_server_controlled_fields_ignored(self):
        task = update_task(task=self.task, actor=self.manager, fields={"status": TaskStatus.IN_PROGRESS})
        self.assertEqual(task.status, TaskStatus.CREATED)  # Should not change


# ---------------------------------------------------------------------------
# delete_task
# ---------------------------------------------------------------------------

class DeleteTaskServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.member = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager)
        add_org_member(self.org, self.member)
        self.project = make_project(self.org, self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.manager, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.member, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, self.owner)

    def test_manager_can_delete(self):
        delete_task(task=self.task, actor=self.manager)
        self.assertFalse(Task.objects.filter(id=self.task.id).exists())

    def test_member_cannot_delete(self):
        with self.assertRaises(TaskPermissionDenied):
            delete_task(task=self.task, actor=self.member)
        self.assertTrue(Task.objects.filter(id=self.task.id).exists())

    def test_completed_task_cannot_be_deleted(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            delete_task(task=self.task, actor=self.manager)
        self.assertTrue(Task.objects.filter(id=self.task.id).exists())


# ---------------------------------------------------------------------------
# assign_collaborator
# ---------------------------------------------------------------------------

class AssignCollaboratorServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.member = make_user("member@example.com")
        self.other_member = make_user("other@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager)
        add_org_member(self.org, self.member)
        add_org_member(self.org, self.other_member)
        self.project = make_project(self.org, self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.manager, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.member, role=ProjectRole.MEMBER)
        ProjectMembership.objects.create(project=self.project, user=self.other_member, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, self.owner)

    def test_manager_can_assign_active_member(self):
        assignment = assign_collaborator(task=self.task, actor=self.manager, user_id=self.member.id)
        self.assertTrue(assignment.is_active)
        self.assertEqual(assignment.user, self.member)

    def test_first_assignment_moves_to_in_progress(self):
        self.assertEqual(self.task.status, TaskStatus.CREATED)
        assign_collaborator(task=self.task, actor=self.manager, user_id=self.member.id)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.IN_PROGRESS)

    def test_reactivate_inactive_assignment(self):
        assignment = TaskAssignment.objects.create(task=self.task, user=self.member, assigned_by=self.manager)
        assignment.is_active = False
        assignment.save()
        reactivated = assign_collaborator(task=self.task, actor=self.manager, user_id=self.member.id)
        self.assertTrue(reactivated.is_active)
        self.assertEqual(reactivated.id, assignment.id)

    def test_member_cannot_assign(self):
        with self.assertRaises(TaskPermissionDenied):
            assign_collaborator(task=self.task, actor=self.member, user_id=self.other_member.id)

    def test_non_project_member_cannot_be_assigned(self):
        outsider = make_user("out@example.com")
        with self.assertRaises(TaskValidationError):
            assign_collaborator(task=self.task, actor=self.manager, user_id=outsider.id)

    def test_nonexistent_user_rejected(self):
        import uuid
        with self.assertRaises(TaskValidationError):
            assign_collaborator(task=self.task, actor=self.manager, user_id=uuid.uuid4())

    def test_completed_task_cannot_be_modified(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            assign_collaborator(task=self.task, actor=self.manager, user_id=self.member.id)


# ---------------------------------------------------------------------------
# remove_collaborator
# ---------------------------------------------------------------------------

class RemoveCollaboratorServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.member = make_user("member@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager)
        add_org_member(self.org, self.member)
        self.project = make_project(self.org, self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.manager, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.member, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, self.owner)
        self.assignment = TaskAssignment.objects.create(task=self.task, user=self.member, assigned_by=self.manager)

    def test_manager_can_remove(self):
        removed = remove_collaborator(task=self.task, actor=self.manager, user_id=self.member.id)
        self.assertFalse(removed.is_active)

    def test_soft_remove_preserves_record(self):
        remove_collaborator(task=self.task, actor=self.manager, user_id=self.member.id)
        self.assertTrue(TaskAssignment.objects.filter(id=self.assignment.id).exists())
        self.assignment.refresh_from_db()
        self.assertFalse(self.assignment.is_active)

    def test_member_cannot_remove(self):
        other = make_user("other@example.com")
        add_org_member(self.org, other)
        ProjectMembership.objects.create(project=self.project, user=other, role=ProjectRole.MEMBER)
        with self.assertRaises(TaskPermissionDenied):
            remove_collaborator(task=self.task, actor=other, user_id=self.member.id)

    def test_removing_non_assigned_user_fails(self):
        outsider = make_user("out@example.com")
        with self.assertRaises(TaskValidationError):
            remove_collaborator(task=self.task, actor=self.manager, user_id=outsider.id)

    def test_removing_already_removed_user_fails(self):
        self.assignment.is_active = False
        self.assignment.save()
        with self.assertRaises(TaskValidationError):
            remove_collaborator(task=self.task, actor=self.manager, user_id=self.member.id)

    def test_completed_task_cannot_be_modified(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            remove_collaborator(task=self.task, actor=self.manager, user_id=self.member.id)


# ---------------------------------------------------------------------------
# submit_task
# ---------------------------------------------------------------------------

class SubmitTaskServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.assignee = make_user("assignee@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager)
        add_org_member(self.org, self.assignee)
        self.project = make_project(self.org, self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.manager, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.assignee, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, self.owner, status=TaskStatus.IN_PROGRESS)
        TaskAssignment.objects.create(task=self.task, user=self.assignee, assigned_by=self.manager)

    def test_active_assignee_can_submit(self):
        submission = submit_task(
            task=self.task,
            actor=self.assignee,
            link_to_task="https://example.com/task",
            description="Done"
        )
        self.assertEqual(submission.task, self.task)
        self.assertEqual(submission.submitted_by, self.assignee)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.IN_REVIEW)

    def test_submit_from_revision_required_allowed(self):
        self.task.status = TaskStatus.REVISION_REQUIRED
        self.task.save()
        submission = submit_task(task=self.task, actor=self.assignee, link_to_task="https://example.com/task")
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.IN_REVIEW)

    def test_non_assignee_cannot_submit(self):
        other = make_user("other@example.com")
        add_org_member(self.org, other)
        ProjectMembership.objects.create(project=self.project, user=other, role=ProjectRole.MEMBER)
        with self.assertRaises(TaskPermissionDenied):
            submit_task(task=self.task, actor=other, link_to_task="https://example.com/task")

    def test_cannot_submit_from_created_status(self):
        self.task.status = TaskStatus.CREATED
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            submit_task(task=self.task, actor=self.assignee, link_to_task="https://example.com/task")

    def test_cannot_submit_from_in_review_status(self):
        self.task.status = TaskStatus.IN_REVIEW
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            submit_task(task=self.task, actor=self.assignee, link_to_task="https://example.com/task")

    def test_cannot_submit_from_completed_status(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            submit_task(task=self.task, actor=self.assignee, link_to_task="https://example.com/task")

    def test_atomic_rollback_on_failure(self):
        # Force a DB error by invalid FK (simulated by testing task status doesn't change on error)
        self.task.status = TaskStatus.CREATED
        self.task.save()
        initial_status = self.task.status
        try:
            submit_task(task=self.task, actor=self.assignee, link_to_task="https://example.com/task")
        except TaskPermissionDenied:
            pass
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, initial_status)


# ---------------------------------------------------------------------------
# review_task
# ---------------------------------------------------------------------------

class ReviewTaskServiceTest(TestCase):

    def setUp(self):
        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.reviewer = make_user("reviewer@example.com")
        self.assignee = make_user("assignee@example.com")
        self.org = make_org("Acme", self.owner)
        add_org_member(self.org, self.manager)
        add_org_member(self.org, self.reviewer)
        add_org_member(self.org, self.assignee)
        self.project = make_project(self.org, self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.manager, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.reviewer, role=ProjectRole.REVIEWER)
        ProjectMembership.objects.create(project=self.project, user=self.assignee, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, self.owner, status=TaskStatus.IN_REVIEW)
        TaskAssignment.objects.create(task=self.task, user=self.assignee, assigned_by=self.manager)
        self.submission = TaskSubmission.objects.create(
            task=self.task,
            submitted_by=self.assignee,
            link_to_task="https://example.com/task"
        )

    def test_manager_can_approve(self):
        reviewed = review_task(
            task=self.task,
            actor=self.manager,
            decision=SubmissionStatus.APPROVED,
            review_comment="Good"
        )
        self.assertEqual(reviewed.status, SubmissionStatus.APPROVED)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.COMPLETED)

    def test_reviewer_can_approve(self):
        reviewed = review_task(
            task=self.task,
            actor=self.reviewer,
            decision=SubmissionStatus.APPROVED
        )
        self.assertEqual(reviewed.status, SubmissionStatus.APPROVED)

    def test_manager_can_reject_with_comment(self):
        reviewed = review_task(
            task=self.task,
            actor=self.manager,
            decision=SubmissionStatus.REJECTED,
            review_comment="Needs work"
        )
        self.assertEqual(reviewed.status, SubmissionStatus.REJECTED)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.REVISION_REQUIRED)

    def test_reviewer_can_reject_with_comment(self):
        reviewed = review_task(
            task=self.task,
            actor=self.reviewer,
            decision=SubmissionStatus.REJECTED,
            review_comment="Fix this"
        )
        self.assertEqual(reviewed.status, SubmissionStatus.REJECTED)

    def test_reject_without_comment_fails(self):
        with self.assertRaises(TaskValidationError):
            review_task(task=self.task, actor=self.manager, decision=SubmissionStatus.REJECTED)

    def test_member_cannot_review(self):
        with self.assertRaises(TaskPermissionDenied):
            review_task(task=self.task, actor=self.assignee, decision=SubmissionStatus.APPROVED)

    def test_self_review_blocked_for_manager(self):
        # Manager submits their own work, then tries to review it
        TaskAssignment.objects.create(task=self.task, user=self.manager, assigned_by=self.owner)
        original_submitter = self.submission.submitted_by
        self.submission.submitted_by = self.manager
        self.submission.save()
        with self.assertRaises(TaskPermissionDenied):
            review_task(task=self.task, actor=self.manager, decision=SubmissionStatus.APPROVED)
        # Restore state for other tests
        self.submission.submitted_by = original_submitter
        self.submission.save()

    def test_self_review_blocked_for_reviewer(self):
        # Reviewer submits their own work, then tries to review it
        TaskAssignment.objects.create(task=self.task, user=self.reviewer, assigned_by=self.manager)
        original_submitter = self.submission.submitted_by
        self.submission.submitted_by = self.reviewer
        self.submission.save()
        with self.assertRaises(TaskPermissionDenied):
            review_task(task=self.task, actor=self.reviewer, decision=SubmissionStatus.APPROVED)
        # Restore state for other tests
        self.submission.submitted_by = original_submitter
        self.submission.save()

    def test_cannot_review_when_not_in_review(self):
        self.task.status = TaskStatus.IN_PROGRESS
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            review_task(task=self.task, actor=self.manager, decision=SubmissionStatus.APPROVED)

    def test_cannot_review_completed_task(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        with self.assertRaises(TaskPermissionDenied):
            review_task(task=self.task, actor=self.manager, decision=SubmissionStatus.APPROVED)

    def test_atomic_rollback_on_failure(self):
        # Try to reject without comment, ensure status doesn't change
        initial_status = self.task.status
        try:
            review_task(task=self.task, actor=self.manager, decision=SubmissionStatus.REJECTED)
        except TaskValidationError:
            pass
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, initial_status)

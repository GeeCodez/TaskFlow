from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization
from apps.projects.models import Project, ProjectMembership, ProjectRole
from apps.tasks.models import Task, TaskAssignment, TaskSubmission, TaskPriority, TaskStatus, SubmissionStatus
from apps.tasks.serializers import (
    TaskWriteSerializer,
    TaskReadSerializer,
    TaskAssignSerializer,
    TaskSubmitSerializer,
    TaskReviewSerializer,
    SubmissionReadSerializer,
)


def make_user(email, username=None):
    return User.objects.create_user(email=email, password="pass", username=username or email.split("@")[0])


def make_org(name="Org", creator=None):
    return Organization.objects.create(name=name, created_by=creator)


def make_project(org, name="Project", creator=None, owner=None, **kwargs):
    return Project.objects.create(organization=org, name=name, created_by=creator, owner=owner, **kwargs)


def make_task(project, title="Task", creator=None, **kwargs):
    return Task.objects.create(project=project, title=title, created_by=creator, **kwargs)


# ---------------------------------------------------------------------------
# TaskWriteSerializer - Security: server-controlled fields protection
# ---------------------------------------------------------------------------

class TaskWriteSerializerTest(TestCase):

    def test_valid_input(self):
        s = TaskWriteSerializer(data={
            "title": "Task 1",
            "description": "Description",
            "priority": TaskPriority.HIGH,
            "due_date": "2026-12-31T00:00:00Z"
        })
        self.assertTrue(s.is_valid(), s.errors)

    def test_title_required(self):
        s = TaskWriteSerializer(data={"description": "no title"})
        self.assertFalse(s.is_valid())
        self.assertIn("title", s.errors)

    def test_project_field_not_accepted(self):
        s = TaskWriteSerializer(data={"title": "Task", "project": "fake"})
        s.is_valid()
        self.assertNotIn("project", s.validated_data)

    def test_status_field_not_accepted(self):
        s = TaskWriteSerializer(data={"title": "Task", "status": TaskStatus.IN_PROGRESS})
        s.is_valid()
        self.assertNotIn("status", s.validated_data)

    def test_created_by_field_not_accepted(self):
        s = TaskWriteSerializer(data={"title": "Task", "created_by": "fake"})
        s.is_valid()
        self.assertNotIn("created_by", s.validated_data)

    def test_id_field_not_accepted(self):
        s = TaskWriteSerializer(data={"title": "Task", "id": "fake-id"})
        s.is_valid()
        self.assertNotIn("id", s.validated_data)

    def test_created_at_field_not_accepted(self):
        s = TaskWriteSerializer(data={"title": "Task", "created_at": "2026-01-01"})
        s.is_valid()
        self.assertNotIn("created_at", s.validated_data)

    def test_updated_at_field_not_accepted(self):
        s = TaskWriteSerializer(data={"title": "Task", "updated_at": "2026-01-01"})
        s.is_valid()
        self.assertNotIn("updated_at", s.validated_data)


# ---------------------------------------------------------------------------
# TaskReadSerializer - Security: no email exposure, read-only enforcement
# ---------------------------------------------------------------------------

class TaskReadSerializerTest(TestCase):

    def setUp(self):
        self.user = make_user("u@example.com")
        self.assignee = make_user("assignee@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, creator=self.user, owner=self.user)
        ProjectMembership.objects.create(project=self.project, user=self.user, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.assignee, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, creator=self.user)

    def test_created_by_exposes_no_email(self):
        data = TaskReadSerializer(self.task).data
        self.assertIn("username", data["created_by"])
        self.assertNotIn("email", data["created_by"])

    def test_active_assignees_expose_no_email(self):
        TaskAssignment.objects.create(task=self.task, user=self.assignee, assigned_by=self.user)
        data = TaskReadSerializer(self.task).data
        if data["active_assignees"]:
            self.assertNotIn("email", data["active_assignees"][0])

    def test_all_fields_are_read_only(self):
        s = TaskReadSerializer(self.task, data={"title": "Hacked", "status": TaskStatus.COMPLETED})
        s.is_valid()
        self.assertNotIn("title", s.validated_data)
        self.assertNotIn("status", s.validated_data)


# ---------------------------------------------------------------------------
# TaskAssignSerializer - Security: UUID format only, no user existence probing
# ---------------------------------------------------------------------------

class TaskAssignSerializerTest(TestCase):

    def test_valid_uuid_format(self):
        import uuid
        s = TaskAssignSerializer(data={"user_id": uuid.uuid4()})
        self.assertTrue(s.is_valid(), s.errors)

    def test_invalid_uuid_format_rejected(self):
        s = TaskAssignSerializer(data={"user_id": "not-a-uuid"})
        self.assertFalse(s.is_valid())
        self.assertIn("user_id", s.errors)

    def test_empty_string_rejected(self):
        s = TaskAssignSerializer(data={"user_id": ""})
        self.assertFalse(s.is_valid())
        self.assertIn("user_id", s.errors)

    def test_missing_field_rejected(self):
        s = TaskAssignSerializer(data={})
        self.assertFalse(s.is_valid())
        self.assertIn("user_id", s.errors)


# ---------------------------------------------------------------------------
# TaskSubmitSerializer - Security: required field enforcement, server fields protected
# ---------------------------------------------------------------------------

class TaskSubmitSerializerTest(TestCase):

    def test_valid_with_link_and_description(self):
        s = TaskSubmitSerializer(data={
            "link_to_task": "https://example.com/task",
            "description": "Done"
        })
        self.assertTrue(s.is_valid(), s.errors)

    def test_link_to_task_required(self):
        s = TaskSubmitSerializer(data={"description": "no link"})
        self.assertFalse(s.is_valid())
        self.assertIn("link_to_task", s.errors)

    def test_empty_link_rejected(self):
        s = TaskSubmitSerializer(data={"link_to_task": ""})
        self.assertFalse(s.is_valid())
        self.assertIn("link_to_task", s.errors)

    def test_invalid_url_rejected(self):
        s = TaskSubmitSerializer(data={"link_to_task": "not-a-url"})
        self.assertFalse(s.is_valid())
        self.assertIn("link_to_task", s.errors)

    def test_task_field_not_accepted(self):
        s = TaskSubmitSerializer(data={"link_to_task": "https://example.com/task", "task": "fake"})
        s.is_valid()
        self.assertNotIn("task", s.validated_data)

    def test_submitted_by_field_not_accepted(self):
        s = TaskSubmitSerializer(data={"link_to_task": "https://example.com/task", "submitted_by": "fake"})
        s.is_valid()
        self.assertNotIn("submitted_by", s.validated_data)

    def test_status_field_not_accepted(self):
        s = TaskSubmitSerializer(data={"link_to_task": "https://example.com/task", "status": SubmissionStatus.APPROVED})
        s.is_valid()
        self.assertNotIn("status", s.validated_data)


# ---------------------------------------------------------------------------
# TaskReviewSerializer - Security: rejection requires comment, decision validation
# ---------------------------------------------------------------------------

class TaskReviewSerializerTest(TestCase):

    def test_approve_without_comment(self):
        s = TaskReviewSerializer(data={"decision": SubmissionStatus.APPROVED})
        self.assertTrue(s.is_valid(), s.errors)

    def test_reject_without_comment_fails(self):
        s = TaskReviewSerializer(data={"decision": SubmissionStatus.REJECTED})
        self.assertFalse(s.is_valid())
        self.assertIn("review_comment", s.errors)

    def test_reject_with_blank_comment_fails(self):
        s = TaskReviewSerializer(data={
            "decision": SubmissionStatus.REJECTED,
            "review_comment": ""
        })
        self.assertFalse(s.is_valid())
        self.assertIn("review_comment", s.errors)

    def test_reject_with_whitespace_only_comment_fails(self):
        s = TaskReviewSerializer(data={
            "decision": SubmissionStatus.REJECTED,
            "review_comment": "   "
        })
        self.assertFalse(s.is_valid())
        self.assertIn("review_comment", s.errors)

    def test_invalid_decision_rejected(self):
        s = TaskReviewSerializer(data={"decision": "INVALID"})
        self.assertFalse(s.is_valid())
        self.assertIn("decision", s.errors)

    def test_missing_decision_rejected(self):
        s = TaskReviewSerializer(data={})
        self.assertFalse(s.is_valid())
        self.assertIn("decision", s.errors)


# ---------------------------------------------------------------------------
# SubmissionReadSerializer - Security: no email exposure, read-only enforcement
# ---------------------------------------------------------------------------

class SubmissionReadSerializerTest(TestCase):

    def setUp(self):
        self.user = make_user("u@example.com")
        self.reviewer = make_user("reviewer@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, creator=self.user, owner=self.user)
        ProjectMembership.objects.create(project=self.project, user=self.user, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.reviewer, role=ProjectRole.REVIEWER)
        self.task = make_task(self.project, creator=self.user)
        self.submission = TaskSubmission.objects.create(
            task=self.task,
            submitted_by=self.user,
            link_to_task="https://example.com/task"
        )

    def test_submitted_by_exposes_no_email(self):
        data = SubmissionReadSerializer(self.submission).data
        self.assertNotIn("email", data["submitted_by"])

    def test_reviewed_by_exposes_no_email(self):
        self.submission.reviewed_by = self.reviewer
        self.submission.save()
        data = SubmissionReadSerializer(self.submission).data
        self.assertNotIn("email", data["reviewed_by"])

    def test_all_fields_are_read_only(self):
        s = SubmissionReadSerializer(self.submission, data={"status": SubmissionStatus.APPROVED, "review_comment": "hacked"})
        s.is_valid()
        self.assertNotIn("status", s.validated_data)
        self.assertNotIn("review_comment", s.validated_data)

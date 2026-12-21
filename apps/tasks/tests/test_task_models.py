from django.db import IntegrityError
from django.test import TestCase

from apps.accounts.models import User
from apps.organizations.models import Organization
from apps.projects.models import Project, ProjectMembership, ProjectRole
from apps.tasks.models import Task, TaskAssignment, TaskSubmission, TaskPriority, TaskStatus, SubmissionStatus


def make_user(email, username=None):
    return User.objects.create_user(email=email, password="pass", username=username or email.split("@")[0])


def make_org(name="Org", creator=None):
    return Organization.objects.create(name=name, created_by=creator)


def make_project(org, name="Project", creator=None, owner=None, **kwargs):
    return Project.objects.create(organization=org, name=name, created_by=creator, owner=owner, **kwargs)


def make_task(project, title="Task", creator=None, **kwargs):
    return Task.objects.create(project=project, title=title, created_by=creator, **kwargs)


class TaskModelTest(TestCase):
    def setUp(self):
        self.user = make_user("user@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, creator=self.user, owner=self.user)
        ProjectMembership.objects.create(project=self.project, user=self.user, role=ProjectRole.PROJECT_MANAGER)

    def test_defaults(self):
        t = make_task(self.project, creator=self.user)
        self.assertEqual(t.status, TaskStatus.CREATED)
        self.assertEqual(t.priority, TaskPriority.MEDIUM)
        self.assertEqual(str(t), t.title)

    def test_due_date_is_optional(self):
        t = make_task(self.project, creator=self.user, due_date=None)
        self.assertIsNone(t.due_date)

    def test_description_can_be_blank(self):
        t = make_task(self.project, creator=self.user, description="")
        self.assertEqual(t.description, "")

    def test_status_choices(self):
        self.assertIn(TaskStatus.CREATED, TaskStatus.values)
        self.assertIn(TaskStatus.IN_PROGRESS, TaskStatus.values)
        self.assertIn(TaskStatus.IN_REVIEW, TaskStatus.values)
        self.assertIn(TaskStatus.REVISION_REQUIRED, TaskStatus.values)
        self.assertIn(TaskStatus.COMPLETED, TaskStatus.values)

    def test_priority_choices(self):
        self.assertIn(TaskPriority.LOW, TaskPriority.values)
        self.assertIn(TaskPriority.MEDIUM, TaskPriority.values)
        self.assertIn(TaskPriority.HIGH, TaskPriority.values)
        self.assertIn(TaskPriority.CRITICAL, TaskPriority.values)


class TaskAssignmentModelTest(TestCase):
    def setUp(self):
        self.user = make_user("user@example.com")
        self.other_user = make_user("other@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, creator=self.user, owner=self.user)
        ProjectMembership.objects.create(project=self.project, user=self.user, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.other_user, role=ProjectRole.MEMBER)
        self.task = make_task(self.project, creator=self.user)

    def test_defaults(self):
        a = TaskAssignment.objects.create(task=self.task, user=self.other_user, assigned_by=self.user)
        self.assertTrue(a.is_active)
        self.assertIn(str(self.other_user), str(a))
        self.assertIn(str(self.task), str(a))

    def test_unique_task_user_constraint(self):
        TaskAssignment.objects.create(task=self.task, user=self.other_user, assigned_by=self.user)
        with self.assertRaises(IntegrityError):
            TaskAssignment.objects.create(task=self.task, user=self.other_user, assigned_by=self.user)

    def test_same_user_can_be_assigned_to_different_tasks(self):
        task2 = make_task(self.project, title="Task 2", creator=self.user)
        TaskAssignment.objects.create(task=self.task, user=self.other_user, assigned_by=self.user)
        a2 = TaskAssignment.objects.create(task=task2, user=self.other_user, assigned_by=self.user)
        self.assertEqual(a2.user, self.other_user)
        self.assertEqual(a2.task, task2)


class TaskSubmissionModelTest(TestCase):
    def setUp(self):
        self.user = make_user("user@example.com")
        self.reviewer = make_user("reviewer@example.com")
        self.org = make_org(creator=self.user)
        self.project = make_project(self.org, creator=self.user, owner=self.user)
        ProjectMembership.objects.create(project=self.project, user=self.user, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.reviewer, role=ProjectRole.REVIEWER)
        self.task = make_task(self.project, creator=self.user)

    def test_defaults(self):
        s = TaskSubmission.objects.create(
            task=self.task,
            submitted_by=self.user,
            link_to_task="https://example.com/task"
        )
        self.assertEqual(s.status, SubmissionStatus.PENDING)
        self.assertIsNone(s.reviewed_by)
        self.assertIsNone(s.reviewed_at)
        self.assertEqual(s.review_comment, "")
        self.assertIn(str(self.task), str(s))
        self.assertIn(str(self.user), str(s))

    def test_description_can_be_blank(self):
        s = TaskSubmission.objects.create(
            task=self.task,
            submitted_by=self.user,
            link_to_task="https://example.com/task",
            description=""
        )
        self.assertEqual(s.description, "")

    def test_status_choices(self):
        self.assertIn(SubmissionStatus.PENDING, SubmissionStatus.values)
        self.assertIn(SubmissionStatus.APPROVED, SubmissionStatus.values)
        self.assertIn(SubmissionStatus.REJECTED, SubmissionStatus.values)

    def test_review_comment_optional_on_approval(self):
        s = TaskSubmission.objects.create(
            task=self.task,
            submitted_by=self.user,
            link_to_task="https://example.com/task"
        )
        s.status = SubmissionStatus.APPROVED
        s.reviewed_by = self.reviewer
        s.reviewed_at = s.submitted_at
        s.save()
        self.assertEqual(s.status, SubmissionStatus.APPROVED)
        self.assertEqual(s.review_comment, "")

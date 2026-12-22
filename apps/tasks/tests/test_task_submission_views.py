from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.organizations.models import OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import create_organization
from apps.projects.models import ProjectMembership, ProjectRole
from apps.projects.services import create_project
from apps.tasks.models import (
    SubmissionStatus,
    Task,
    TaskAssignment,
    TaskStatus,
)
from django.utils import timezone


def make_user(email):
    return User.objects.create_user(
        email=email,
        password="pass",
        username=email.split("@")[0],
    )


class TaskSubmissionViewTestBase(TestCase):

    def setUp(self):
        self.client = APIClient()
        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.member = make_user("member@example.com")
        self.other_member = make_user("other-member@example.com")
        self.reviewer = make_user("reviewer@example.com")
        self.outsider = make_user("outsider@example.com")

        self.org = create_organization(name="Submission Org", creator=self.owner)
        for user in (
            self.manager,
            self.member,
            self.other_member,
            self.reviewer,
        ):
            OrganizationMembership.objects.create(
                organization=self.org,
                user=user,
                role=OrganizationRole.MEMBER,
                is_active=True,
            )

        self.project = create_project(
            organization=self.org,
            name="Submission Project",
            creator=self.owner,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.manager,
            role=ProjectRole.PROJECT_MANAGER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.member,
            role=ProjectRole.MEMBER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.other_member,
            role=ProjectRole.MEMBER,
        )
        ProjectMembership.objects.create(
            project=self.project,
            user=self.reviewer,
            role=ProjectRole.REVIEWER,
        )

        self.task = Task.objects.create(
            project=self.project,
            title="Submission Task",
            created_by=self.owner,
            status=TaskStatus.IN_PROGRESS,
        )
        self.assignment = TaskAssignment.objects.create(
            task=self.task,
            user=self.member,
            assigned_by=self.manager,
        )

    def auth(self, user):
        self.client.force_authenticate(user=user)

    def submission_url(self, task=None):
        task = task or self.task
        return f"/api/tasks/{task.pk}/submissions/"

    def review_url(self, task=None):
        return f"{self.submission_url(task).rstrip('/')}/review/"


class TaskSubmitViewTest(TaskSubmissionViewTestBase):

    def test_assigned_member_can_submit(self):
        self.auth(self.member)
        response = self.client.post(
            self.submission_url(),
            {"link_to_task": "https://example.com/work", "description": "Done"},
        )
        self.assertEqual(response.status_code, 201)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.IN_REVIEW)
        self.assertEqual(response.data["status"], SubmissionStatus.PENDING)

    def test_unassigned_member_cannot_submit(self):
        self.auth(self.other_member)
        response = self.client.post(
            self.submission_url(),
            {"link_to_task": "https://example.com/work"},
        )
        self.assertEqual(response.status_code, 403)

    def test_removed_assignee_cannot_submit(self):
        self.assignment.is_active = False
        self.assignment.save()
        self.auth(self.member)
        response = self.client.post(
            self.submission_url(),
            {"link_to_task": "https://example.com/work"},
        )
        self.assertEqual(response.status_code, 403)

    def test_outsider_gets_404(self):
        self.auth(self.outsider)
        response = self.client.post(
            self.submission_url(),
            {"link_to_task": "https://example.com/work"},
        )
        self.assertEqual(response.status_code, 404)

    def test_inactive_project_member_gets_404(self):
        membership = ProjectMembership.objects.get(
            project=self.project,
            user=self.member,
        )
        membership.is_active = False
        membership.save()
        self.auth(self.member)
        response = self.client.post(
            self.submission_url(),
            {"link_to_task": "https://example.com/work"},
        )
        self.assertEqual(response.status_code, 404)

    def test_submit_requires_link(self):
        self.auth(self.member)
        response = self.client.post(self.submission_url(), {"description": "Done"})
        self.assertEqual(response.status_code, 400)

    def test_unauthenticated_cannot_submit(self):
        response = self.client.post(
            self.submission_url(),
            {"link_to_task": "https://example.com/work"},
        )
        self.assertEqual(response.status_code, 401)


class TaskSubmissionHistoryViewTest(TaskSubmissionViewTestBase):

    def setUp(self):
        super().setUp()
        self.task.status = TaskStatus.IN_REVIEW
        self.task.save()
        self.submission = self.task.submissions.create(
            submitted_by=self.member,
            link_to_task="https://example.com/work",
            description="First submission",
        )

    def test_pm_can_view_all_history(self):
        self.auth(self.manager)
        response = self.client.get(self.submission_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_reviewer_can_view_all_history(self):
        self.auth(self.reviewer)
        response = self.client.get(self.submission_url())
        self.assertEqual(response.status_code, 200)

    def test_assigned_member_can_view_history(self):
        self.auth(self.member)
        response = self.client.get(self.submission_url())
        self.assertEqual(response.status_code, 200)

    def test_unassigned_member_gets_403(self):
        self.auth(self.other_member)
        response = self.client.get(self.submission_url())
        self.assertEqual(response.status_code, 403)

    def test_outsider_gets_404(self):
        self.auth(self.outsider)
        response = self.client.get(self.submission_url())
        self.assertEqual(response.status_code, 404)

    def test_history_does_not_expose_email(self):
        self.auth(self.manager)
        response = self.client.get(self.submission_url())
        self.assertNotIn("email", str(response.data))

    def test_history_has_stable_tie_breaking_order(self):
        tied_at = timezone.now()
        second = self.task.submissions.create(
            submitted_by=self.member,
            link_to_task="https://example.com/second",
        )
        self.submission.__class__.objects.filter(
            pk__in=[self.submission.pk, second.pk],
        ).update(submitted_at=tied_at)
        self.auth(self.manager)
        response = self.client.get(self.submission_url())
        ids = [item["id"] for item in response.data]
        expected = sorted(
            [str(self.submission.pk), str(second.pk)],
            reverse=True,
        )
        self.assertEqual(ids[:2], expected)

    def test_malformed_task_id_returns_404(self):
        self.auth(self.manager)
        response = self.client.get("/api/tasks/not-a-uuid/submissions/")
        self.assertEqual(response.status_code, 404)


class TaskSubmissionReviewViewTest(TaskSubmissionViewTestBase):

    def setUp(self):
        super().setUp()
        self.task.status = TaskStatus.IN_REVIEW
        self.task.save()
        self.submission = self.task.submissions.create(
            submitted_by=self.member,
            link_to_task="https://example.com/work",
        )

    def test_pm_can_approve_submission(self):
        self.auth(self.manager)
        response = self.client.post(
            self.review_url(),
            {"decision": SubmissionStatus.APPROVED},
        )
        self.assertEqual(response.status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.COMPLETED)
        self.submission.refresh_from_db()
        self.assertEqual(self.submission.status, SubmissionStatus.APPROVED)

    def test_reviewer_can_reject_submission(self):
        self.auth(self.reviewer)
        response = self.client.post(
            self.review_url(),
            {
                "decision": SubmissionStatus.REJECTED,
                "review_comment": "Please revise.",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.REVISION_REQUIRED)

    def test_member_cannot_review(self):
        self.auth(self.member)
        response = self.client.post(
            self.review_url(),
            {"decision": SubmissionStatus.APPROVED},
        )
        self.assertEqual(response.status_code, 403)

    def test_pm_self_review_is_403(self):
        self.submission.submitted_by = self.manager
        self.submission.save()
        self.auth(self.manager)
        response = self.client.post(
            self.review_url(),
            {"decision": SubmissionStatus.APPROVED},
        )
        self.assertEqual(response.status_code, 403)

    def test_reviewer_self_review_is_403(self):
        self.submission.submitted_by = self.reviewer
        self.submission.save()
        self.auth(self.reviewer)
        response = self.client.post(
            self.review_url(),
            {"decision": SubmissionStatus.APPROVED},
        )
        self.assertEqual(response.status_code, 403)

    def test_rejection_requires_comment(self):
        self.auth(self.manager)
        response = self.client.post(
            self.review_url(),
            {"decision": SubmissionStatus.REJECTED, "review_comment": ""},
        )
        self.assertEqual(response.status_code, 400)

    def test_outsider_gets_404(self):
        self.auth(self.outsider)
        response = self.client.post(
            self.review_url(),
            {"decision": SubmissionStatus.APPROVED},
        )
        self.assertEqual(response.status_code, 404)

import uuid

from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.organizations.models import OrganizationMembership, OrganizationRole
from apps.organizations.services.organization_services import create_organization
from apps.projects.models import Project, ProjectMembership, ProjectRole
from apps.projects.services import create_project
from apps.tasks.models import Task, TaskAssignment, TaskStatus


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_user(email):
    return User.objects.create_user(email=email, password="pass", username=email.split("@")[0])


def add_org_member(org, user, role=OrganizationRole.MEMBER):
    return OrganizationMembership.objects.create(organization=org, user=user, role=role, is_active=True)


def make_task(project, creator, **kwargs):
    return Task.objects.create(project=project, title="Test Task", created_by=creator, **kwargs)


def assign(task, user, by):
    return TaskAssignment.objects.create(task=task, user=user, assigned_by=by)


# ---------------------------------------------------------------------------
# Base fixture
# ---------------------------------------------------------------------------

class TaskViewTestBase(TestCase):
    """
    One org, one project with four roles: owner (PM), manager (PM),
    member, reviewer. Plus an outsider and a user from a separate project.
    """

    def setUp(self):
        self.client = APIClient()

        self.owner = make_user("owner@example.com")
        self.manager = make_user("manager@example.com")
        self.member = make_user("member@example.com")
        self.reviewer = make_user("reviewer@example.com")
        self.outsider = make_user("outsider@example.com")

        self.org = create_organization(name="Acme", creator=self.owner)
        for u in [self.manager, self.member, self.reviewer]:
            add_org_member(self.org, u)

        self.project = create_project(organization=self.org, name="Alpha", creator=self.owner)
        ProjectMembership.objects.create(project=self.project, user=self.manager, role=ProjectRole.PROJECT_MANAGER)
        ProjectMembership.objects.create(project=self.project, user=self.member, role=ProjectRole.MEMBER)
        ProjectMembership.objects.create(project=self.project, user=self.reviewer, role=ProjectRole.REVIEWER)

        # Separate project — tasks here must never be reachable via self.project URLs
        other_org = create_organization(name="Other Org", creator=self.outsider)
        self.other_project = create_project(organization=other_org, name="Beta", creator=self.outsider)
        self.other_task = make_task(self.other_project, self.outsider)

        self.task = make_task(self.project, self.owner)

    # URL builders
    def list_url(self, project_id=None):
        pid = project_id or self.project.pk
        return f"/api/projects/{pid}/tasks/"

    def detail_url(self, task_id=None):
        tid = task_id or self.task.pk
        return f"/api/tasks/{tid}/"

    def assign_url(self, task_id=None):
        tid = task_id or self.task.pk
        return f"/api/tasks/{tid}/assign/"

    def remove_assign_url(self, user_id, task_id=None):
        tid = task_id or self.task.pk
        return f"/api/tasks/{tid}/assign/{user_id}/"

    def auth(self, user):
        self.client.force_authenticate(user=user)


# ---------------------------------------------------------------------------
# List  GET /projects/<project_id>/tasks/
# ---------------------------------------------------------------------------

class TaskListTest(TaskViewTestBase):

    def test_pm_can_list(self):
        self.auth(self.manager)
        r = self.client.get(self.list_url())
        self.assertEqual(r.status_code, 200)

    def test_member_can_list(self):
        self.auth(self.member)
        r = self.client.get(self.list_url())
        self.assertEqual(r.status_code, 200)

    def test_reviewer_can_list(self):
        self.auth(self.reviewer)
        r = self.client.get(self.list_url())
        self.assertEqual(r.status_code, 200)

    def test_unauthenticated_cannot_list(self):
        r = self.client.get(self.list_url())
        self.assertEqual(r.status_code, 401)

    def test_outsider_gets_404(self):
        self.auth(self.outsider)
        r = self.client.get(self.list_url())
        self.assertEqual(r.status_code, 404)

    def test_nonexistent_project_returns_404(self):
        self.auth(self.manager)
        r = self.client.get(self.list_url(project_id=uuid.uuid4()))
        self.assertEqual(r.status_code, 404)

    def test_list_only_returns_tasks_for_this_project(self):
        self.auth(self.manager)
        r = self.client.get(self.list_url())
        ids = [t["id"] for t in r.data]
        self.assertIn(str(self.task.pk), ids)
        self.assertNotIn(str(self.other_task.pk), ids)

    def test_inactive_member_gets_404(self):
        m = ProjectMembership.objects.get(project=self.project, user=self.member)
        m.is_active = False
        m.save()
        self.auth(self.member)
        r = self.client.get(self.list_url())
        self.assertEqual(r.status_code, 404)

    def test_response_does_not_expose_email(self):
        self.auth(self.manager)
        r = self.client.get(self.list_url())
        self.assertNotIn("email", str(r.data))


# ---------------------------------------------------------------------------
# Create  POST /projects/<project_id>/tasks/
# ---------------------------------------------------------------------------

class TaskCreateTest(TaskViewTestBase):

    def _payload(self):
        return {"title": "New Task"}

    def test_pm_can_create(self):
        self.auth(self.manager)
        r = self.client.post(self.list_url(), self._payload())
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["title"], "New Task")

    def test_member_cannot_create(self):
        self.auth(self.member)
        r = self.client.post(self.list_url(), self._payload())
        self.assertEqual(r.status_code, 403)

    def test_reviewer_cannot_create(self):
        self.auth(self.reviewer)
        r = self.client.post(self.list_url(), self._payload())
        self.assertEqual(r.status_code, 403)

    def test_outsider_cannot_create(self):
        self.auth(self.outsider)
        r = self.client.post(self.list_url(), self._payload())
        self.assertEqual(r.status_code, 404)

    def test_unauthenticated_cannot_create(self):
        r = self.client.post(self.list_url(), self._payload())
        self.assertEqual(r.status_code, 401)

    def test_status_is_server_controlled(self):
        self.auth(self.manager)
        r = self.client.post(self.list_url(), {**self._payload(), "status": "COMPLETED"})
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data["status"], TaskStatus.CREATED)

    def test_created_by_is_server_controlled(self):
        self.auth(self.manager)
        r = self.client.post(self.list_url(), {**self._payload(), "created_by": str(self.outsider.pk)})
        self.assertEqual(r.status_code, 201)
        task = Task.objects.get(pk=r.data["id"])
        self.assertEqual(task.created_by, self.manager)

    def test_project_is_taken_from_url_not_payload(self):
        self.auth(self.manager)
        r = self.client.post(self.list_url(), {**self._payload(), "project": str(self.other_project.pk)})
        self.assertEqual(r.status_code, 201)
        task = Task.objects.get(pk=r.data["id"])
        self.assertEqual(task.project, self.project)

    def test_cannot_create_task_in_other_project_via_url(self):
        # manager has no membership in other_project
        self.auth(self.manager)
        r = self.client.post(self.list_url(project_id=self.other_project.pk), self._payload())
        self.assertEqual(r.status_code, 404)


# ---------------------------------------------------------------------------
# Retrieve  GET /tasks/<pk>/
# ---------------------------------------------------------------------------

class TaskRetrieveTest(TaskViewTestBase):

    def test_pm_can_retrieve(self):
        self.auth(self.manager)
        r = self.client.get(self.detail_url())
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["id"], str(self.task.pk))

    def test_member_can_retrieve(self):
        self.auth(self.member)
        r = self.client.get(self.detail_url())
        self.assertEqual(r.status_code, 200)

    def test_reviewer_can_retrieve(self):
        self.auth(self.reviewer)
        r = self.client.get(self.detail_url())
        self.assertEqual(r.status_code, 200)

    def test_outsider_gets_404(self):
        self.auth(self.outsider)
        r = self.client.get(self.detail_url())
        self.assertEqual(r.status_code, 404)

    def test_unauthenticated_gets_401(self):
        r = self.client.get(self.detail_url())
        self.assertEqual(r.status_code, 401)

    def test_cross_project_task_id_returns_404(self):
        # other_task exists but belongs to other_project — must not be reachable
        self.auth(self.manager)
        r = self.client.get(self.detail_url(task_id=self.other_task.pk))
        self.assertEqual(r.status_code, 404)

    def test_nonexistent_task_returns_404(self):
        self.auth(self.manager)
        r = self.client.get(self.detail_url(task_id=uuid.uuid4()))
        self.assertEqual(r.status_code, 404)

    def test_response_does_not_expose_email(self):
        self.auth(self.manager)
        r = self.client.get(self.detail_url())
        self.assertNotIn("email", str(r.data))

    def test_inactive_member_gets_404(self):
        m = ProjectMembership.objects.get(project=self.project, user=self.member)
        m.is_active = False
        m.save()
        self.auth(self.member)
        r = self.client.get(self.detail_url())
        self.assertEqual(r.status_code, 404)


# ---------------------------------------------------------------------------
# Update  PATCH /tasks/<pk>/
# ---------------------------------------------------------------------------

class TaskUpdateTest(TaskViewTestBase):

    def test_pm_can_update(self):
        self.auth(self.manager)
        r = self.client.patch(self.detail_url(), {"title": "Updated"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data["title"], "Updated")

    def test_member_cannot_update(self):
        self.auth(self.member)
        r = self.client.patch(self.detail_url(), {"title": "Updated"})
        self.assertEqual(r.status_code, 403)

    def test_reviewer_cannot_update(self):
        self.auth(self.reviewer)
        r = self.client.patch(self.detail_url(), {"title": "Updated"})
        self.assertEqual(r.status_code, 403)

    def test_outsider_cannot_update(self):
        self.auth(self.outsider)
        r = self.client.patch(self.detail_url(), {"title": "Updated"})
        self.assertEqual(r.status_code, 404)

    def test_unauthenticated_cannot_update(self):
        r = self.client.patch(self.detail_url(), {"title": "Updated"})
        self.assertEqual(r.status_code, 401)

    def test_put_is_not_allowed(self):
        self.auth(self.manager)
        r = self.client.put(self.detail_url(), {"title": "Updated"})
        self.assertEqual(r.status_code, 405)

    def test_status_cannot_be_patched(self):
        self.auth(self.manager)
        r = self.client.patch(self.detail_url(), {"status": TaskStatus.COMPLETED})
        self.assertEqual(r.status_code, 200)
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.CREATED)

    def test_completed_task_cannot_be_updated(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        self.auth(self.manager)
        r = self.client.patch(self.detail_url(), {"title": "Updated"})
        self.assertEqual(r.status_code, 403)

    def test_cross_project_task_cannot_be_updated(self):
        self.auth(self.manager)
        r = self.client.patch(self.detail_url(task_id=self.other_task.pk), {"title": "Hacked"})
        self.assertEqual(r.status_code, 404)


# ---------------------------------------------------------------------------
# Delete  DELETE /tasks/<pk>/
# ---------------------------------------------------------------------------

class TaskDeleteTest(TaskViewTestBase):

    def test_pm_can_delete(self):
        self.auth(self.manager)
        r = self.client.delete(self.detail_url())
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Task.objects.filter(pk=self.task.pk).exists())

    def test_member_cannot_delete(self):
        self.auth(self.member)
        r = self.client.delete(self.detail_url())
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Task.objects.filter(pk=self.task.pk).exists())

    def test_reviewer_cannot_delete(self):
        self.auth(self.reviewer)
        r = self.client.delete(self.detail_url())
        self.assertEqual(r.status_code, 403)

    def test_outsider_cannot_delete(self):
        self.auth(self.outsider)
        r = self.client.delete(self.detail_url())
        self.assertEqual(r.status_code, 404)

    def test_unauthenticated_cannot_delete(self):
        r = self.client.delete(self.detail_url())
        self.assertEqual(r.status_code, 401)

    def test_completed_task_cannot_be_deleted(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        self.auth(self.manager)
        r = self.client.delete(self.detail_url())
        self.assertEqual(r.status_code, 403)
        self.assertTrue(Task.objects.filter(pk=self.task.pk).exists())

    def test_cross_project_task_cannot_be_deleted(self):
        self.auth(self.manager)
        r = self.client.delete(self.detail_url(task_id=self.other_task.pk))
        self.assertEqual(r.status_code, 404)
        self.assertTrue(Task.objects.filter(pk=self.other_task.pk).exists())


# ---------------------------------------------------------------------------
# Assign  POST /tasks/<pk>/assign/
# ---------------------------------------------------------------------------

class TaskAssignTest(TaskViewTestBase):

    def test_pm_can_assign_project_member(self):
        self.auth(self.manager)
        r = self.client.post(self.assign_url(), {"user_id": str(self.member.pk)})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(TaskAssignment.objects.filter(task=self.task, user=self.member, is_active=True).exists())

    def test_member_cannot_assign(self):
        self.auth(self.member)
        r = self.client.post(self.assign_url(), {"user_id": str(self.reviewer.pk)})
        self.assertEqual(r.status_code, 403)

    def test_reviewer_cannot_assign(self):
        self.auth(self.reviewer)
        r = self.client.post(self.assign_url(), {"user_id": str(self.member.pk)})
        self.assertEqual(r.status_code, 403)

    def test_outsider_cannot_assign(self):
        self.auth(self.outsider)
        r = self.client.post(self.assign_url(), {"user_id": str(self.member.pk)})
        self.assertEqual(r.status_code, 404)

    def test_unauthenticated_cannot_assign(self):
        r = self.client.post(self.assign_url(), {"user_id": str(self.member.pk)})
        self.assertEqual(r.status_code, 401)

    def test_cannot_assign_non_project_member(self):
        self.auth(self.manager)
        r = self.client.post(self.assign_url(), {"user_id": str(self.outsider.pk)})
        self.assertEqual(r.status_code, 400)

    def test_cannot_assign_nonexistent_user(self):
        self.auth(self.manager)
        r = self.client.post(self.assign_url(), {"user_id": str(uuid.uuid4())})
        self.assertEqual(r.status_code, 400)

    def test_first_assignment_moves_task_to_in_progress(self):
        self.assertEqual(self.task.status, TaskStatus.CREATED)
        self.auth(self.manager)
        self.client.post(self.assign_url(), {"user_id": str(self.member.pk)})
        self.task.refresh_from_db()
        self.assertEqual(self.task.status, TaskStatus.IN_PROGRESS)

    def test_completed_task_cannot_be_assigned(self):
        self.task.status = TaskStatus.COMPLETED
        self.task.save()
        self.auth(self.manager)
        r = self.client.post(self.assign_url(), {"user_id": str(self.member.pk)})
        self.assertEqual(r.status_code, 403)

    def test_cross_project_task_cannot_be_assigned(self):
        self.auth(self.manager)
        r = self.client.post(self.assign_url(task_id=self.other_task.pk), {"user_id": str(self.member.pk)})
        self.assertEqual(r.status_code, 404)

    def test_reactivate_removed_assignment(self):
        a = assign(self.task, self.member, self.manager)
        a.is_active = False
        a.save()
        self.task.status = TaskStatus.IN_PROGRESS
        self.task.save()
        self.auth(self.manager)
        r = self.client.post(self.assign_url(), {"user_id": str(self.member.pk)})
        self.assertEqual(r.status_code, 200)
        a.refresh_from_db()
        self.assertTrue(a.is_active)


# ---------------------------------------------------------------------------
# Remove assign  DELETE /tasks/<pk>/assign/<user_id>/
# ---------------------------------------------------------------------------

class TaskRemoveAssignTest(TaskViewTestBase):

    def setUp(self):
        super().setUp()
        self.task.status = TaskStatus.IN_PROGRESS
        self.task.save()
        self.assignment = assign(self.task, self.member, self.manager)

    def test_pm_can_remove_assignee(self):
        self.auth(self.manager)
        r = self.client.delete(self.remove_assign_url(self.member.pk))
        self.assertEqual(r.status_code, 200)
        self.assignment.refresh_from_db()
        self.assertFalse(self.assignment.is_active)

    def test_removal_is_soft(self):
        self.auth(self.manager)
        self.client.delete(self.remove_assign_url(self.member.pk))
        self.assertTrue(TaskAssignment.objects.filter(pk=self.assignment.pk).exists())

    def test_member_cannot_remove_assignee(self):
        self.auth(self.member)
        r = self.client.delete(self.remove_assign_url(self.member.pk))
        self.assertEqual(r.status_code, 403)

    def test_reviewer_cannot_remove_assignee(self):
        self.auth(self.reviewer)
        r = self.client.delete(self.remove_assign_url(self.member.pk))
        self.assertEqual(r.status_code, 403)

    def test_outsider_cannot_remove_assignee(self):
        self.auth(self.outsider)
        r = self.client.delete(self.remove_assign_url(self.member.pk))
        self.assertEqual(r.status_code, 404)

    def test_unauthenticated_cannot_remove_assignee(self):
        r = self.client.delete(self.remove_assign_url(self.member.pk))
        self.assertEqual(r.status_code, 401)

    def test_removing_unassigned_user_returns_400(self):
        self.auth(self.manager)
        r = self.client.delete(self.remove_assign_url(self.reviewer.pk))
        self.assertEqual(r.status_code, 400)

    def test_removing_already_removed_user_returns_400(self):
        self.assignment.is_active = False
        self.assignment.save()
        self.auth(self.manager)
        r = self.client.delete(self.remove_assign_url(self.member.pk))
        self.assertEqual(r.status_code, 400)

from django.urls import path

from .views import TaskSubmissionViewSet, TaskViewSet

app_name = "tasks"

task_list = TaskViewSet.as_view({"get": "list", "post": "create"})
task_detail = TaskViewSet.as_view({"get": "retrieve", "patch": "partial_update", "delete": "destroy"})
task_assign = TaskViewSet.as_view({"post": "assign"})
task_remove_assign = TaskViewSet.as_view({"delete": "remove_assign"})
submission_list_create = TaskSubmissionViewSet.as_view({"get": "list", "post": "create"})
submission_review = TaskSubmissionViewSet.as_view({"post": "review"})

urlpatterns = [
    path("projects/<uuid:project_id>/tasks/", task_list, name="task-list-create"),
    path("tasks/<uuid:pk>/", task_detail, name="task-detail"),
    path("tasks/<uuid:pk>/assign/", task_assign, name="task-assign"),
    path("tasks/<uuid:pk>/assign/<uuid:user_id>/", task_remove_assign, name="task-remove-assign"),
    path("tasks/<uuid:task_id>/submissions/", submission_list_create, name="submission-list-create"),
    path("tasks/<uuid:task_id>/submissions/review/", submission_review, name="submission-review"),
]

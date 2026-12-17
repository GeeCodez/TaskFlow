from django.urls import path
from .views import (
    BulkAddProjectMembersView,
    ProjectDetailView,
    ProjectListCreateView,
    ProjectMemberDetailView,
    ProjectMemberListAddView,
)

app_name = "projects"

urlpatterns = [
    path("", ProjectListCreateView.as_view(), name="project-list-create"),
    path("<uuid:project_id>/", ProjectDetailView.as_view(), name="project-detail"),
    path("<uuid:project_id>/members/", ProjectMemberListAddView.as_view(), name="project-member-list-add"),
    path("<uuid:project_id>/members/bulk/", BulkAddProjectMembersView.as_view(), name="project-member-bulk-add"),
    path("<uuid:project_id>/members/<uuid:membership_id>/", ProjectMemberDetailView.as_view(), name="project-member-detail"),
]

from django.urls import include, path

from .views import (
    LeaveOrganizationView,
    MemberDetailView,
    MemberListAddView,
    OrganizationDetailView,
    OrganizationListCreateView,
    TransferOwnershipView,
)

app_name = "organizations"

urlpatterns = [
    path("", OrganizationListCreateView.as_view(), name="list-create"),
    path("<uuid:organization_id>/", OrganizationDetailView.as_view(), name="detail"),
    path("<uuid:organization_id>/projects/", include("apps.projects.urls")),
    path("<uuid:organization_id>/members/", MemberListAddView.as_view(), name="member-list-add"),
    path("<uuid:organization_id>/members/<uuid:membership_id>/", MemberDetailView.as_view(), name="member-detail"),
    path("<uuid:organization_id>/leave/", LeaveOrganizationView.as_view(), name="leave"),
    path("<uuid:organization_id>/transfer-ownership/", TransferOwnershipView.as_view(), name="transfer-ownership"),
]

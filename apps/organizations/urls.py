from django.urls import path

from .views import OrganizationDetailView, OrganizationListCreateView

app_name = "organizations"

urlpatterns = [
    # Phase 5
    path("", OrganizationListCreateView.as_view(), name="list-create"),
    path("<uuid:organization_id>/", OrganizationDetailView.as_view(), name="detail"),

    # Phase 6 — membership routes registered here once views are implemented
    # path("<uuid:organization_id>/members/",                          MemberListAddView.as_view(),      name="member-list-add"),
    # path("<uuid:organization_id>/members/<uuid:membership_id>/",     MemberDetailView.as_view(),       name="member-detail"),
    # path("<uuid:organization_id>/members/<uuid:membership_id>/",     MemberRoleUpdateView.as_view(),   name="member-role-update"),
    # path("<uuid:organization_id>/members/<uuid:membership_id>/",     MemberRemoveView.as_view(),       name="member-remove"),
    # path("<uuid:organization_id>/leave/",                            LeaveOrganizationView.as_view(),  name="leave"),
    # path("<uuid:organization_id>/transfer-ownership/",               TransferOwnershipView.as_view(),  name="transfer-ownership"),
]

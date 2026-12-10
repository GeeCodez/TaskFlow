from django.urls import path

from .views import (
    MemberAddView,
    MemberRemoveView,
    OrganizationCreateView,
    OrganizationDetailView,
)

app_name = "organizations"

urlpatterns = [
    path("", OrganizationCreateView.as_view(), name="create"),
    path("<uuid:org_pk>/", OrganizationDetailView.as_view(), name="detail"),
    path("<uuid:org_pk>/members/", MemberAddView.as_view(), name="member-add"),
    path(
        "<uuid:org_pk>/members/<uuid:user_pk>/",
        MemberRemoveView.as_view(),
        name="member-remove",
    ),
]

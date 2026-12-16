import uuid

from django.conf import settings
from django.db import models


class Organization(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_organizations")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class OrganizationRole(models.TextChoices):
    OWNER = "OWNER", "Owner"
    ADMIN = "ADMIN", "Administrator"
    MEMBER = "MEMBER", "Member"


class OrganizationMembership(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="organization_memberships")
    role = models.CharField(max_length=20, choices=OrganizationRole.choices, default=OrganizationRole.MEMBER)
    joined_at = models.DateTimeField(auto_now_add=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["organization", "user"], name="unique_org_membership")
        ]
        ordering = ["joined_at"]

    def __str__(self):
        return f"{self.user} - {self.organization} ({self.role})"


# class ProjectStatus(models.TextChoices):
#     ACTIVE = "ACTIVE", "Active"
#     COMPLETED = "COMPLETED", "Completed"
#     ARCHIVED = "ARCHIVED", "Archived"


# class Project(models.Model):
#     id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
#     organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="projects")
#     name = models.CharField(max_length=255)
#     description = models.TextField(blank=True)
#     created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="created_projects")
#     status = models.CharField(max_length=20, choices=ProjectStatus.choices, default=ProjectStatus.ACTIVE)
#     created_at = models.DateTimeField(auto_now_add=True)
#     updated_at = models.DateTimeField(auto_now=True)

#     class Meta:
#         ordering = ["name"]

#     def __str__(self):
#         return self.name


# class ProjectRole(models.TextChoices):
#     PROJECT_MANAGER = "PROJECT_MANAGER", "Project Manager"
#     DEVELOPER = "DEVELOPER", "Developer"
#     REVIEWER = "REVIEWER", "Reviewer"


# class ProjectMembership(models.Model):
#     id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
#     project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="memberships")
#     user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="project_memberships")
#     role = models.CharField(max_length=20, choices=ProjectRole.choices, default=ProjectRole.DEVELOPER)
#     added_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="added_project_memberships")
#     joined_at = models.DateTimeField(auto_now_add=True)
#     is_active = models.BooleanField(default=True)

#     class Meta:
#         constraints = [
#             models.UniqueConstraint(fields=["project", "user"], name="unique_project_membership")
#         ]
#         ordering = ["joined_at"]

#     def __str__(self):
#         return f"{self.user} - {self.project} ({self.role})"
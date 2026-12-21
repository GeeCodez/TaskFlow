from rest_framework import serializers

from apps.projects.serializers import ProjectMemberUserSerializer as BasicUserSerializer
from apps.tasks.models import Task, TaskAssignment, TaskSubmission, SubmissionStatus


class TaskWriteSerializer(serializers.ModelSerializer):

    class Meta:
        model = Task
        fields = ("title", "description", "priority", "due_date")


class TaskReadSerializer(serializers.ModelSerializer):
    created_by = BasicUserSerializer(read_only=True)
    active_assignees = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = (
            "id", "project", "title", "description", "created_by",
            "priority", "status", "due_date", "created_at", "updated_at",
            "active_assignees",
        )

    def get_active_assignees(self, obj):
        if hasattr(obj, "active_assignments"):
            assignments = obj.active_assignments
        else:
            assignments = obj.assignments.filter(is_active=True).select_related("user")
        return BasicUserSerializer([a.user for a in assignments], many=True).data


class TaskAssignSerializer(serializers.Serializer):
    user_id = serializers.UUIDField()


class TaskSubmitSerializer(serializers.ModelSerializer):

    class Meta:
        model = TaskSubmission
        fields = ("link_to_task", "description")


class TaskReviewSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=[SubmissionStatus.APPROVED, SubmissionStatus.REJECTED])
    review_comment = serializers.CharField(required=False, allow_blank=True, default="")

    def validate(self, attrs):
        if attrs["decision"] == SubmissionStatus.REJECTED and not attrs.get("review_comment"):
            raise serializers.ValidationError({"review_comment": "Review comment is required when rejecting."})
        return attrs


class SubmissionReadSerializer(serializers.ModelSerializer):
    submitted_by = BasicUserSerializer(read_only=True)
    reviewed_by = BasicUserSerializer(read_only=True)

    class Meta:
        model = TaskSubmission
        fields = (
            "id", "task", "submitted_by", "description", "link_to_task",
            "status", "reviewed_by", "review_comment", "submitted_at", "reviewed_at",
        )

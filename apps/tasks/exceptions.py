class TaskPermissionDenied(Exception):
    """The actor can see the resource but lacks permission for the action (→ 403)."""


class TaskNotFound(Exception):
    """The resource does not exist or the actor cannot see it (→ 404)."""


class TaskValidationError(Exception):
    """Invalid input for a task, assignment, or submission operation (→ 400)."""

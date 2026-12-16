class ProjectPermissionDenied(Exception):
    """The actor can see the resource but lacks permission for the action (→ 403)."""


class ProjectNotFound(Exception):
    """The resource does not exist or the actor cannot see it (→ 404)."""


class ProjectValidationError(Exception):
    """Invalid input for a project or membership operation (→ 400)."""

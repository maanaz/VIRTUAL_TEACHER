class TeacherError(Exception):
    """Base class for errors safe to show in the classroom UI."""


class TeacherBusyError(TeacherError):
    """Raised after retries and model fallback are exhausted."""


class InvalidTransitionError(TeacherError):
    """Raised when an action is not valid in the current lesson state."""

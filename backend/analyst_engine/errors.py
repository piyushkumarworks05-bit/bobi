class EngineError(ValueError):
    """An actionable, safe-to-display input or state error."""

    def __init__(self, message, *, details=None):
        super().__init__(message)
        self.details = details or {}


class ClarificationRequired(EngineError):
    """Parsing would require an unapproved interpretation."""


class Conflict(EngineError):
    """The reviewed base version no longer matches the current version."""

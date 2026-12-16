"""Logic tier: custom exception used by every validation and business rule."""


class ValidationError(Exception):
    """Raised when input is invalid or a business rule is broken.

    The message is the exact text shown to the user (gr.Error in the UI).
    """

    def __init__(self, message: str, rule: str | None = None):
        super().__init__(message)
        self.message = message
        self.rule = rule


class IdentityError(Exception):
    """Raised when a request has no usable sign-in, before any route runs.

    The status is the reason and the code is what the page maps to its own words:
    ``no_session`` sends the page to the sign-in screen, ``unbound`` and ``blocked``
    are about this person, and ``unavailable`` means the project could not answer,
    which is never shown as a wrong password.
    """

    REASONS = {
        "no_session": (401, "sign_in_required", "Please sign in."),
        "unbound": (403, "not_set_up", "This account isn't set up in ParkSense yet. Ask the garage owner to add you."),
        "blocked": (403, "blocked", "This account is blocked. Ask the garage owner."),
        "unavailable": (503, "unavailable", "The sign-in service could not be reached. Try again in a minute."),
    }

    def __init__(self, status: str):
        self.status = status
        self.http_status, self.code, self.message = self.REASONS.get(status, self.REASONS["no_session"])
        super().__init__(self.message)

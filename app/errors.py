class UserFacingError(RuntimeError):
    """An error whose message is written for the user and safe to return.

    Anything else that goes wrong is logged on the server and answered with
    a generic message.
    """

    status_code = 500


class InvalidInputError(UserFacingError):
    status_code = 400


class RepoNotIngestedError(UserFacingError):
    status_code = 404


class RepoTooLargeError(UserFacingError):
    status_code = 413

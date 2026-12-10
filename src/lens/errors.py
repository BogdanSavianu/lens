"""Errors and the exit codes they map to. The codes are a contract (AGENTS.md): never renumber them."""

PASS = 0           # the run judged everything and found nothing at or above the fail level
FINDINGS = 1       # findings at or above the fail level
CANNOT_JUDGE = 2   # the run couldn't judge: the app didn't reach a scene, a loaded Mac, a blank capture
CONFIG = 3         # lens.yml is missing or wrong
ENVIRONMENT = 4    # a tool, simulator or app build is missing
USAGE = 64         # the command line itself was wrong


class LensError(Exception):
    """An error with an exit code and a hint for what to do next."""

    code = ENVIRONMENT

    def __init__(self, message: str, hint: str | None = None):
        super().__init__(message)
        self.message = message
        self.hint = hint

    def to_json(self) -> dict:
        return {"type": type(self).__name__, "code": self.code, "message": self.message, "hint": self.hint}


class ConfigError(LensError):
    code = CONFIG


class EnvironmentProblem(LensError):
    code = ENVIRONMENT


class CannotJudge(LensError):
    code = CANNOT_JUDGE

"""Expected refusals at the intake boundary."""


class Failure(Exception):
    def __init__(self, code: str, *, reason: str | None = None):
        self.code = code
        self.reason = reason or code
        super().__init__(code)

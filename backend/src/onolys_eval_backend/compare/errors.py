"""Compare read failures and the HTTP status they map to."""


class GoldHashMismatch(ValueError):
    """Stored gold does not match the group's pinned content hash."""


class ReadLimitExceeded(ValueError):
    """The group exceeds the configured bounded compare input size."""


class CompareError(Exception):
    """A compare read that cannot be served; `status` and `code` map to the HTTP error."""
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code

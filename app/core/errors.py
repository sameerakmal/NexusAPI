class InsufficientCreditsError(Exception):
    def __init__(self, balance: int, required: int):
        super().__init__("Insufficient credits")
        self.balance = balance
        self.required = required


class DuplicateIdempotencyRequestError(Exception):
    def __init__(self, response_status: int, response_body: dict):
        super().__init__("Duplicate idempotency key")
        self.response_status = response_status
        self.response_body = response_body


class IdempotencyInProgressError(Exception):
    pass

"""One error shape for HTTP, SSE and WebSocket. Messages are written for the person using the app."""


class AppError(Exception):
    def __init__(self, code: str, message: str, status: int = 400, retryable: bool = False):
        super().__init__(code)
        self.code, self.message, self.status, self.retryable = code, message, status, retryable

    def body(self) -> dict:
        return {"code": self.code, "message": self.message, "retryable": self.retryable}


def invalid_key(name: str) -> AppError:
    return AppError("invalid_key", f"{name} didn't accept this key. Check that you copied all of it.", 401)


def from_status(name: str, status: int, detail: str = "") -> AppError:
    """Map a provider's HTTP status to something a person can act on."""
    if status == 401 or "API_KEY_INVALID" in detail or "API key not valid" in detail:
        return invalid_key(name)
    if status == 403:
        return AppError("no_permission", f"This {name} key isn't allowed to do that. Check its restrictions.", 403)
    if status in (402, 429):
        return AppError("quota", f"{name} says this key is out of credit or over its limit. Wait a little, or choose another model in Setup.", 429, True)
    if status in (400, 404):
        return AppError("model_unavailable", f"{name} couldn't use this model. Choose another one.", 400)
    return AppError("provider_down", f"{name} isn't responding right now. Try again shortly.", 502, True)

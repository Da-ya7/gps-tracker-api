import math
import threading
import time
from collections import deque

from fastapi import HTTPException, Request, status

from app.core.config import settings

_RequestKey = tuple[str, str]
_request_times: dict[_RequestKey, deque[float]] = {}
_request_times_lock = threading.Lock()


def enforce_auth_rate_limit(request: Request) -> None:
    if settings.app_env == "test":
        return
    client_ip = request.client.host if request.client is not None else "unknown"
    key = (client_ip, request.url.path)
    now = time.monotonic()
    retry_after = 0
    with _request_times_lock:
        _prune_expired_requests(now)
        requests = _request_times.setdefault(key, deque())
        window_seconds = settings.auth_rate_limit_window_seconds
        if len(requests) >= settings.auth_rate_limit_per_minute:
            retry_after = max(
                1,
                math.ceil(window_seconds - (now - requests[0])),
            )
        else:
            requests.append(now)
    if retry_after:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts",
            headers={"Retry-After": str(retry_after)},
        )


def _prune_expired_requests(now: float) -> None:
    window_seconds = settings.auth_rate_limit_window_seconds
    for key, requests in tuple(_request_times.items()):
        while requests and now - requests[0] >= window_seconds:
            requests.popleft()
        if not requests:
            del _request_times[key]

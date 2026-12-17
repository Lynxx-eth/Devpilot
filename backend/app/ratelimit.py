"""Small in-memory rate limiter. One owner and one process, so no shared store is needed."""
import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

# (requests, seconds) per client address. Writes are tighter than reads.
READ_LIMIT = (600, 60)
WRITE_LIMIT = (120, 60)


def client_key(request: Request) -> str:
    # The Next.js proxy forwards the browser's address in x-forwarded-for.
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        return fwd.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


hits: dict[tuple[str, bool], deque] = defaultdict(deque)


class RateLimitMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # noqa: ANN001
        if not request.url.path.startswith("/api/") or request.url.path == "/api/health":
            return await call_next(request)
        write = request.method not in ("GET", "HEAD", "OPTIONS")
        limit, window = WRITE_LIMIT if write else READ_LIMIT
        q = hits[(client_key(request), write)]
        t = time.monotonic()
        while q and q[0] <= t - window:
            q.popleft()
        if len(q) >= limit:
            retry = max(1, int(window - (t - q[0])))
            return JSONResponse({"detail": "Too many requests. Slow down and try again shortly."}, status_code=429,
                                headers={"Retry-After": str(retry)})
        q.append(t)
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Cache-Control", "no-store")
        return response

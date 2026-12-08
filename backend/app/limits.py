from collections import deque
from time import monotonic

from starlette.responses import JSONResponse

PROTECTED = {"/api/agent/ask", "/api/opposition/report", "/api/reports/generate",
             "/api/tactics/heatmaps/generate", "/api/tactics/heatmaps/compare", "/api/tactics/heatmaps/zones"}

class AnalyticsRateLimit:
    """Process-local bound for expensive user-initiated requests."""

    def __init__(self, app, per_minute=16, concurrency=4):
        self.app = app
        self.per_minute = per_minute
        self.concurrency = concurrency
        self.clients = {}
        self.active = 0

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in PROTECTED:
            return await self.app(scope, receive, send)
        now = monotonic()
        for client in list(self.clients):
            queue = self.clients[client]
            while queue and queue[0] <= now - 60:
                queue.popleft()
            if not queue:
                del self.clients[client]
        ip = (scope.get("client") or ("unknown", 0))[0]
        queue = self.clients.get(ip)
        overloaded = self.active >= self.concurrency or (queue is None and len(self.clients) >= 4096)
        throttled = queue is not None and len(queue) >= self.per_minute
        if overloaded or throttled:
            delay = max(1, int(61 - (now - queue[0]))) if throttled else 3
            response = JSONResponse({"detail": "The analytics service is busy. Wait briefly before trying again."},
                                    status_code=429, headers={"Retry-After": str(delay)})
            return await response(scope, receive, send)
        self.clients.setdefault(ip, deque()).append(now)
        self.active += 1
        try:
            return await self.app(scope, receive, send)
        finally:
            self.active -= 1

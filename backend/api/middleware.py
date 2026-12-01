"""
Security response headers middleware for HealthTag.

- Sets `X-Robots-Tag: noindex, nofollow` on `/t/` and `/api/public/` responses.
- Sets `Cache-Control: no-store, no-cache, must-revalidate, private` on
  authenticated and protected API responses so patient PII is never cached.
"""


class SecurityHeadersMiddleware:
    PROTECTED_PREFIXES = (
        "/api/tags/",
        "/api/records/",
        "/api/me/",
        "/api/patient/",
        "/api/doctor/",
        "/api/auth/doctor/",
        "/api/receptionist/",
        "/api/admissions/",
        "/api/beds/",
        "/api/billing/",
        "/api/notifications/",
        "/api/claims/",
        "/api/insurer/",
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path or ""

        if path.startswith("/api/public/") or path.startswith("/t/"):
            response["X-Robots-Tag"] = "noindex, nofollow"

        has_auth = bool(
            (getattr(request, "user", None) and request.user.is_authenticated)
            or request.META.get("HTTP_AUTHORIZATION")
        )
        if has_auth or path.startswith(self.PROTECTED_PREFIXES):
            response["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
            response["Pragma"] = "no-cache"

        return response

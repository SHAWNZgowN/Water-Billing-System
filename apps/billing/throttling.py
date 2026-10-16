from rest_framework.settings import api_settings
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle


class AuthTokenRateThrottle(SimpleRateThrottle):
    """Throttle for JWT authentication endpoints (/api/v1/token/ and /api/v1/token/refresh/).

    Throttles requests per client IP to mitigate brute-force credential stuffing and abuse.
    Uses the 'auth_token' scope in DRF settings.
    """

    scope = "auth_token"

    def get_rate(self):
        rates = getattr(api_settings, "DEFAULT_THROTTLE_RATES", {})
        if self.scope in rates and rates[self.scope] is not None:
            return rates[self.scope]
        return "20/minute"

    def get_cache_key(self, request, view):
        return self.cache_format % {
            "scope": self.scope,
            "ident": self.get_ident(request),
        }


class PlumberSubmissionRateThrottle(UserRateThrottle):
    """Throttle for plumber meter reading submissions.

    Throttles requests per authenticated plumber user to prevent accidental retry loops,
    automated flooding, or abuse. Appropriate for V1 mobile field workflows.
    Uses the 'plumber_submission' scope in DRF settings.
    """

    scope = "plumber_submission"

    def get_rate(self):
        rates = getattr(api_settings, "DEFAULT_THROTTLE_RATES", {})
        if self.scope in rates and rates[self.scope] is not None:
            return rates[self.scope]
        return "120/hour"


class PlumberUnsafeMethodThrottle(PlumberSubmissionRateThrottle):
    """Submission throttle that exempts safe history reads.

    Shares the ``plumber_submission`` scope (and therefore the per-user bucket)
    with :class:`PlumberSubmissionRateThrottle` so POST submissions through the
    ``plumber-readings`` collection alias count exactly like submissions through
    ``plumber-submission``. GET history/detail reads never consume the budget.
    """

    def allow_request(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        return super().allow_request(request, view)

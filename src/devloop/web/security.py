"""Single-operator proxy authentication and signed, same-origin CSRF protection."""

import hashlib
import hmac
import secrets
import time
from urllib.parse import parse_qs, urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse

from devloop.settings import Settings

MAX_BODY_BYTES = 65536


def failure(code: str, message: str, status: int):
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


class OperatorAccess:
    def __init__(self, settings: Settings):
        if settings.environment == "development" and (
            not settings.operator_proxy_secret or not settings.csrf_secret
        ):
            raise ValueError(
                "The hosted web service requires operator_proxy_secret and csrf_secret"
            )
        self.settings = settings
        self.secret = (
            settings.csrf_secret.get_secret_value()
            if settings.csrf_secret
            else secrets.token_urlsafe(48)
        )
        self.origin = settings.public_base_url.rstrip("/")
        self.secure = self.origin.startswith("https://")
        self.cookie = "__Host-devloop-csrf" if self.secure else "devloop-csrf"

    def signature(self, value: str) -> str:
        return hmac.new(self.secret.encode(), value.encode(), hashlib.sha256).hexdigest()

    def new_token(self) -> str:
        value = f"{int(time.time())}.{secrets.token_urlsafe(32)}"
        return f"{value}.{self.signature(value)}"

    def valid_token(self, token: str) -> bool:
        if len(token) > 200:
            return False
        try:
            stamp, nonce, signature = token.split(".")
            age = time.time() - int(stamp)
            return (
                0 <= age < 86400
                and bool(nonce)
                and hmac.compare_digest(signature, self.signature(f"{stamp}.{nonce}"))
            )
        except (ValueError, TypeError):
            return False

    @staticmethod
    def matches(value: str, secret) -> bool:
        return bool(
            secret
            and value
            and hmac.compare_digest(value.encode(), secret.get_secret_value().encode())
        )

    async def dispatch(self, request: Request, call_next):
        path = request.url.path
        public_internal = path.startswith(("/static/", "/documentation/", "/health/")) or path in (
            "/documentation",
            "/api/v1/status",
            "/api/openapi.json",
            "/api/docs",
        )
        api_authenticated = self.matches(
            request.headers.get("X-DevLoop-Api-Key", ""), self.settings.operator_api_token
        )
        proxy_authenticated = self.matches(
            request.headers.get("X-DevLoop-Proxy", ""), self.settings.operator_proxy_secret
        ) and bool(request.headers.get("X-DevLoop-Operator"))
        local_access = (
            self.settings.environment in ("local", "test")
            and self.settings.operator_proxy_secret is None
        )
        if not public_internal and not (api_authenticated or proxy_authenticated or local_access):
            return failure("unauthorized", "Sign in through the operator gateway.", 401)
        request.state.api_authenticated = api_authenticated
        token = request.cookies.get(self.cookie, "")
        request.state.csrf_token = token if self.valid_token(token) else self.new_token()
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            # Require a declared, bounded body; browser forms and API clients set this.
            length = request.headers.get("content-length", "")
            if not length.isdecimal():
                return failure("length_required", "Send a Content-Length header.", 411)
            if int(length) > MAX_BODY_BYTES:
                return failure("too_large", "The request is too large.", 413)
            body = await request.body()
            if len(body) > MAX_BODY_BYTES:
                return failure("too_large", "The request is too large.", 413)
            if not api_authenticated:
                origin = request.headers.get("origin", "")
                if not origin and request.headers.get("referer"):
                    parsed = urlsplit(request.headers["referer"])
                    origin = f"{parsed.scheme}://{parsed.netloc}"
                if origin != self.origin or request.headers.get("sec-fetch-site") == "cross-site":
                    return failure("csrf", "Reload this page before saving.", 403)
                supplied = request.headers.get("X-CSRF-Token", "")
                if (
                    request.headers.get("content-type", "").split(";")[0]
                    == "application/x-www-form-urlencoded"
                ):
                    try:
                        fields = parse_qs(body.decode(), max_num_fields=40, keep_blank_values=True)
                        supplied = fields.get("_csrf", [""])[0]
                    except (ValueError, UnicodeDecodeError):
                        return failure("invalid_form", "The form could not be read.", 400)
                if not self.valid_token(token) or not hmac.compare_digest(
                    token.encode(), supplied.encode()
                ):
                    return failure("csrf", "Reload this page before saving.", 403)
        response = await call_next(request)
        if request.method == "GET" and not public_internal and not api_authenticated:
            response.set_cookie(
                self.cookie,
                request.state.csrf_token,
                max_age=86400,
                secure=self.secure,
                httponly=True,
                samesite="strict",
                path="/",
            )
        return response

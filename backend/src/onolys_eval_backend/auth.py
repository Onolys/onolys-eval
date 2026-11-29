"""Separate Firebase user and Google service-account OIDC trust boundaries."""

import asyncio
from threading import Lock
from typing import Any, Protocol

import firebase_admin
import requests
from cachecontrol import CacheControl
from firebase_admin import auth as firebase_auth
from google.auth import exceptions
from google.auth.transport.requests import Request
from google.oauth2 import id_token

from onolys_eval_backend.allowlist import AllowlistMiddleware, ClaimsVerifier, bearer_token, deny
from onolys_eval_backend.config import EvalConfig

GOOGLE_ISSUERS = frozenset({"accounts.google.com", "https://accounts.google.com"})
_FIREBASE_APP_LOCK = Lock()


def _firebase_app(project: str) -> firebase_admin.App:
    # Firebase's named-app registry also shares the SDK's certificate cache per project.
    with _FIREBASE_APP_LOCK:
        name = f"eval-auth-{project}"
        try:
            return firebase_admin.get_app(name)
        except ValueError:
            return firebase_admin.initialize_app(options={"projectId": project}, name=name)


class FirebaseUserVerifier:
    """Verify user tokens against the configured Firebase project through its SDK."""

    def __init__(self, project: str) -> None:
        self.project = project

    def verify_claims(self, token: str) -> dict[str, Any]:
        return firebase_auth.verify_id_token(token, app=_firebase_app(self.project))


class TokenVerifier(Protocol):
    def verify(self, token: str) -> dict[str, Any]: ...


class TaskOidcVerifier:
    """Google validates task signatures and claims, with standard HTTP certificate caching."""

    def __init__(self, audience: str, *, request=None) -> None:
        self.audience = audience
        self.request = request if request is not None else Request(
            session=CacheControl(requests.Session())
        )

    def verify(self, token: str) -> dict[str, Any]:
        return id_token.verify_oauth2_token(token, self.request, audience=self.audience)


class EvalAuthMiddleware:
    """Only the exact /internal/tasks/ namespace uses the task identity gate."""

    def __init__(
        self,
        app,
        config: EvalConfig,
        verifier: ClaimsVerifier | None = None,
        task_verifier: TokenVerifier | None = None,
    ) -> None:
        self.app = app
        self.config = config
        self.users = AllowlistMiddleware(
            app, verifier or FirebaseUserVerifier(config.auth_project), config.allowed_emails
        )
        self.task_verifier = task_verifier or TaskOidcVerifier(config.task_audience)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/internal/tasks/"):
            return await self.users(scope, receive, send)
        # Cloud Tasks request headers are metadata, never proof of caller identity.
        token = bearer_token(scope)
        if token is None:
            return await deny(send, 401, "unauthenticated", "Authentication required.")
        try:
            claims = await asyncio.to_thread(self.task_verifier.verify, token)
        except exceptions.TransportError:
            return await deny(send, 503, "upstream_unavailable", "Service temporarily unavailable.")
        except (ValueError, exceptions.GoogleAuthError):
            return await deny(send, 401, "unauthenticated", "Authentication required.")
        if (
            claims.get("iss") not in GOOGLE_ISSUERS
            or claims.get("aud") != self.config.task_audience
            or claims.get("email") != self.config.tasks_sa
            or claims.get("email_verified") is not True
        ):
            return await deny(send, 403, "forbidden", "Not allowed.")
        return await self.app(scope, receive, send)

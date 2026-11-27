"""Minimal OAuth client for the RAR demo.

Covers loading settings, PKCE, Pushed Authorization Requests (PAR), a one-shot
localhost callback listener, the code-for-token exchange, and access token
verification. It uses only `requests`, `PyJWT`, `python-dotenv`, and the
Python standard library.
"""

import base64
import hashlib
import json
import os
import secrets
import sys
import time
from dataclasses import dataclass
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlencode, urlparse

import jwt
import requests
from dotenv import load_dotenv

REQUIRED_SETTINGS = (
    "AUTH0_DOMAIN",
    "AUTH0_CLIENT_ID",
    "AUTH0_CLIENT_SECRET",
    "AUTH0_AUDIENCE",
    "AUTH0_CALLBACK_URL",
)
HTTP_TIMEOUT_SECONDS = 15
CALLBACK_TIMEOUT_SECONDS = 180


class OAuthError(Exception):
    """An error response from Auth0, kept as (error, error_description)."""

    def __init__(self, step, error, description, status=None):
        self.step = step
        self.error = error
        self.description = description
        self.status = status
        super().__init__(f"{step} failed: {error}: {description}")


@dataclass(frozen=True)
class Config:
    domain: str
    client_id: str
    client_secret: str
    audience: str
    callback_url: str

    @property
    def issuer(self):
        return f"https://{self.domain}/"

    @property
    def jwks_url(self):
        return f"https://{self.domain}/.well-known/jwks.json"


def load_config():
    """Read settings from .env and stop with a clear message if any are missing."""
    load_dotenv()
    values = {name: os.getenv(name, "").strip() for name in REQUIRED_SETTINGS}
    missing = [name for name, value in values.items() if not value]
    placeholders = [name for name, value in values.items() if value.startswith("REPLACE")]
    problems = [f"  - {name} is missing" for name in missing]
    problems += [f"  - {name} still has its REPLACE placeholder" for name in placeholders]
    if "://" in values["AUTH0_DOMAIN"]:
        problems.append("  - AUTH0_DOMAIN must not include https://")
    if problems:
        sys.exit(
            "Configuration error. Fix these settings in .env (see .env.example):\n"
            + "\n".join(problems)
        )
    return Config(
        domain=values["AUTH0_DOMAIN"],
        client_id=values["AUTH0_CLIENT_ID"],
        client_secret=values["AUTH0_CLIENT_SECRET"],
        audience=values["AUTH0_AUDIENCE"],
        callback_url=values["AUTH0_CALLBACK_URL"],
    )


def new_pkce_pair():
    """Return (code_verifier, code_challenge) for PKCE with S256."""
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def push_authorization_request(cfg, scope, authorization_details=None):
    """Send the authorization request to /oauth/par over the back channel.

    Returns (par_response, state, code_verifier, sent_params). `sent_params`
    is a copy of what was sent, with the client secret hidden, for display.
    """
    state = secrets.token_urlsafe(24)
    verifier, challenge = new_pkce_pair()
    params = {
        "client_id": cfg.client_id,
        "response_type": "code",
        "redirect_uri": cfg.callback_url,
        "audience": cfg.audience,
        "scope": scope,
        "state": state,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    if authorization_details is not None:
        params["authorization_details"] = json.dumps(authorization_details)

    response = requests.post(
        f"https://{cfg.domain}/oauth/par",
        data={**params, "client_secret": cfg.client_secret},
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    body = _json_or_text(response)
    if response.status_code != 201:
        raise OAuthError("PAR", body.get("error"), body.get("error_description"), response.status_code)

    sent = {**params, "client_secret": "(sent, hidden here)"}
    if authorization_details is not None:
        sent["authorization_details"] = authorization_details
    return body, state, verifier, sent


def authorize_url(cfg, request_uri):
    """The browser URL. It carries only the client ID and the PAR reference."""
    return f"https://{cfg.domain}/authorize?" + urlencode(
        {"client_id": cfg.client_id, "request_uri": request_uri}
    )


def wait_for_callback(cfg, expected_state):
    """Serve http://<callback host>:<port>/<path> until Auth0 redirects back once.

    Binds to 127.0.0.1 only. Returns the authorization code after checking `state`.
    """
    callback = urlparse(cfg.callback_url)
    result = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlparse(self.path)
            if url.path != callback.path:
                self.send_response(404)
                self.end_headers()
                return
            result.update({key: values[0] for key, values in parse_qs(url.query).items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"<p>Done. You can close this tab and return to the terminal.</p>")

        def log_message(self, format, *args):  # noqa: A002 - name matches the base class
            pass  # silence the default per-request log line to keep the terminal output clean

    server = HTTPServer(("127.0.0.1", callback.port or 80), CallbackHandler)
    server.timeout = 1
    deadline = time.monotonic() + CALLBACK_TIMEOUT_SECONDS
    try:
        while not result and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()

    if not result:
        raise OAuthError("Callback", "timeout", f"no redirect within {CALLBACK_TIMEOUT_SECONDS} seconds")
    if "error" in result:
        raise OAuthError("Callback", result["error"], result.get("error_description"))
    if not secrets.compare_digest(result.get("state", ""), expected_state):
        raise OAuthError("Callback", "state_mismatch", "returned state does not match the one sent")
    return result["code"]


def exchange_code(cfg, code, code_verifier):
    """Exchange the authorization code at /oauth/token (same client auth as PAR)."""
    response = requests.post(
        f"https://{cfg.domain}/oauth/token",
        data={
            "grant_type": "authorization_code",
            "client_id": cfg.client_id,
            "client_secret": cfg.client_secret,
            "code": code,
            "code_verifier": code_verifier,
            "redirect_uri": cfg.callback_url,
        },
        timeout=HTTP_TIMEOUT_SECONDS,
    )
    body = _json_or_text(response)
    if response.status_code != 200:
        raise OAuthError("Token exchange", body.get("error"), body.get("error_description"), response.status_code)
    return body


@lru_cache(maxsize=None)
def _jwks_client(jwks_url):
    return jwt.PyJWKClient(jwks_url)


def verify_access_token(cfg, token):
    """Verify signature (RS256 only), issuer, audience, and expiry. Return the claims."""
    signing_key = _jwks_client(cfg.jwks_url).get_signing_key_from_jwt(token)
    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        audience=cfg.audience,
        issuer=cfg.issuer,
        options={"require": ["exp", "iat", "iss", "aud", "sub"]},
    )


def _json_or_text(response):
    try:
        return response.json()
    except ValueError:
        return {"error": f"http_{response.status_code}", "error_description": response.text[:200]}

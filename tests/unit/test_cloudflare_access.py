"""Unit tests for the Cloudflare Access middleware."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import get_settings
from app.middleware import cloudflare_access
from app.middleware.cloudflare_access import (
    CloudflareAccessMiddleware,
    CloudflareAccessVerifier,
    is_protected_path,
)

TEAM = "testteam.cloudflareaccess.com"
AUD = "test-aud-tag"


@pytest.fixture(scope="module")
def keys():
    good = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return good, other


class _FakeSigningKey:
    def __init__(self, key):
        self.key = key


class _FakeJWKClient:
    """Returns the public key of the good private key for any token."""

    def __init__(self, public_key):
        self.public_key = public_key

    def get_signing_key_from_jwt(self, token):
        return _FakeSigningKey(self.public_key)


def _make_token(private_key, **overrides):
    now = int(time.time())
    claims = {
        "iss": f"https://{TEAM}",
        "aud": [AUD],
        "email": "person@cascadebackcountryalliance.com",
        "iat": now,
        "exp": now + 300,
    }
    claims.update(overrides)
    return jwt.encode(claims, private_key, algorithm="RS256")


def _make_app(verifier):
    app = FastAPI()
    app.add_middleware(CloudflareAccessMiddleware, verifier=verifier)

    @app.get("/api/dashboard/surveys")
    def surveys():
        return {"ok": True}

    @app.get("/dashboard/")
    def dashboard_page():
        return {"page": True}

    @app.post("/webhook/sms")
    def webhook():
        return {"webhook": True}

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


@pytest.fixture
def client(keys):
    good, _ = keys
    verifier = CloudflareAccessVerifier(TEAM, AUD)
    verifier._jwks_client = _FakeJWKClient(good.public_key())
    return TestClient(_make_app(verifier))


@pytest.mark.parametrize(
    "path,expected",
    [
        ("/dashboard", True),
        ("/dashboard/", True),
        ("/dashboard/assets/app.js", True),
        ("//dashboard/", True),
        ("/api/dashboard/surveys", True),
        ("/api/dashboard/surveys/x/export", True),
        ("/webhook/sms", False),
        ("/health", False),
        ("/", False),
        ("/api/other", False),
    ],
)
def test_is_protected_path(path, expected):
    assert is_protected_path(path) is expected


def test_valid_token_allows_api(client, keys):
    token = _make_token(keys[0])
    r = client.get("/api/dashboard/surveys", headers={"Cf-Access-Jwt-Assertion": token})
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_valid_token_allows_static_page(client, keys):
    token = _make_token(keys[0])
    r = client.get("/dashboard/", headers={"Cf-Access-Jwt-Assertion": token})
    assert r.status_code == 200


def test_missing_token_is_rejected(client):
    assert client.get("/api/dashboard/surveys").status_code == 403
    assert client.get("/dashboard/").status_code == 403


def test_wrong_signature_is_rejected(client, keys):
    token = _make_token(keys[1])
    r = client.get("/api/dashboard/surveys", headers={"Cf-Access-Jwt-Assertion": token})
    assert r.status_code == 403


def test_wrong_audience_is_rejected(client, keys):
    token = _make_token(keys[0], aud=["another-app"])
    r = client.get("/api/dashboard/surveys", headers={"Cf-Access-Jwt-Assertion": token})
    assert r.status_code == 403


def test_wrong_issuer_is_rejected(client, keys):
    token = _make_token(keys[0], iss="https://otherteam.cloudflareaccess.com")
    r = client.get("/api/dashboard/surveys", headers={"Cf-Access-Jwt-Assertion": token})
    assert r.status_code == 403


def test_expired_token_is_rejected(client, keys):
    past = int(time.time()) - 3600
    token = _make_token(keys[0], iat=past - 300, exp=past)
    r = client.get("/api/dashboard/surveys", headers={"Cf-Access-Jwt-Assertion": token})
    assert r.status_code == 403


def test_unsigned_token_is_rejected(client):
    token = jwt.encode(
        {"iss": f"https://{TEAM}", "aud": AUD, "exp": int(time.time()) + 300},
        key=None,
        algorithm="none",
    )
    r = client.get("/api/dashboard/surveys", headers={"Cf-Access-Jwt-Assertion": token})
    assert r.status_code == 403


def test_garbage_token_is_rejected(client):
    r = client.get("/api/dashboard/surveys", headers={"Cf-Access-Jwt-Assertion": "not-a-jwt"})
    assert r.status_code == 403


def test_unprotected_paths_need_no_token(client):
    assert client.post("/webhook/sms").status_code == 200
    assert client.get("/health").status_code == 200


@pytest.fixture
def unconfigured(monkeypatch):
    monkeypatch.setenv("CF_ACCESS_TEAM_DOMAIN", "")
    monkeypatch.setenv("CF_ACCESS_AUD", "")
    get_settings.cache_clear()
    yield monkeypatch
    get_settings.cache_clear()


def test_unconfigured_development_allows(unconfigured):
    unconfigured.setenv("ENVIRONMENT", "development")
    get_settings.cache_clear()
    client = TestClient(_make_app(None))
    assert client.get("/api/dashboard/surveys").status_code == 200


@pytest.mark.parametrize("env", ["staging", "production"])
def test_unconfigured_non_development_rejects(unconfigured, env):
    unconfigured.setenv("ENVIRONMENT", env)
    get_settings.cache_clear()
    client = TestClient(_make_app(None))
    assert client.get("/api/dashboard/surveys").status_code == 403
    assert client.post("/webhook/sms").status_code == 200


def test_verifier_built_from_settings(monkeypatch):
    monkeypatch.setenv("CF_ACCESS_TEAM_DOMAIN", f"https://{TEAM}/")
    monkeypatch.setenv("CF_ACCESS_AUD", AUD)
    get_settings.cache_clear()
    try:
        middleware = CloudflareAccessMiddleware(app=None)
        verifier = middleware._get_verifier()
        assert isinstance(verifier, cloudflare_access.CloudflareAccessVerifier)
        assert verifier.issuer == f"https://{TEAM}"
        assert verifier.audience == AUD
    finally:
        get_settings.cache_clear()

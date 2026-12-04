"""Tests for the dashboard static file fallback to index.html."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.main import SPAStaticFiles


def _client(tmp_path):
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    app = FastAPI()
    app.mount("/dashboard", SPAStaticFiles(directory=str(tmp_path), html=True))
    return TestClient(app)


def test_client_route_returns_index(tmp_path):
    client = _client(tmp_path)
    r = client.get("/dashboard/surveys/s1/responses/12")
    assert r.status_code == 200
    assert "app" in r.text


def test_root_and_assets_are_served(tmp_path):
    client = _client(tmp_path)
    assert client.get("/dashboard/").status_code == 200
    assert client.get("/dashboard/assets/app.js").text == "console.log(1)"


def test_missing_file_with_extension_is_404(tmp_path):
    client = _client(tmp_path)
    assert client.get("/dashboard/assets/missing.js").status_code == 404

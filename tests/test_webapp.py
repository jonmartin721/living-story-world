"""Tests for webapp startup, middleware, and configuration."""


import importlib
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


class TestWebappStartup:
    """Test webapp initialization and startup."""

    def test_app_creation(self):
        """App can be created."""
        from living_storyworld.webapp import app

        assert app is not None
        assert app.title == "Living Storyworld"

    def test_cors_middleware_configured(self):
        """CORS middleware is configured."""
        from living_storyworld.webapp import app

        # Check that CORS middleware is in the middleware stack
        middleware_classes = [m.cls.__name__ for m in app.user_middleware]
        assert "CORSMiddleware" in middleware_classes

    def test_security_headers_middleware(self):
        """Security headers middleware is configured."""
        from living_storyworld.webapp import app

        # Check we have custom middleware
        assert len(app.user_middleware) > 0

    def test_routers_mounted(self):
        """API routers are mounted."""
        from living_storyworld.webapp import app

        # Check routes exist
        routes = app.openapi()["paths"]
        assert any("/api/worlds" in route for route in routes)
        assert any("/api/settings" in route for route in routes)
        assert any("/api/generate" in route for route in routes)


class TestSecurityMiddleware:
    """Test security middleware headers."""

    def test_security_headers_applied(self):
        """Security headers are applied to responses."""
        from living_storyworld.webapp import app

        client = TestClient(app)

        # Make request to root
        response = client.get("/")

        # Check security headers
        assert "X-Content-Type-Options" in response.headers
        assert response.headers["X-Content-Type-Options"] == "nosniff"

        assert "X-Frame-Options" in response.headers
        assert response.headers["X-Frame-Options"] == "DENY"

        assert "X-XSS-Protection" in response.headers


class TestStaticFileServing:
    """Test static file serving."""

    def test_root_serves_index(self):
        """Root path serves index.html."""
        from living_storyworld.webapp import app

        client = TestClient(app)
        response = client.get("/")

        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]

    def test_worlds_static_files(self):
        """Worlds static files are served."""
        from living_storyworld.storage import WORLDS_DIR
        from living_storyworld.webapp import app

        picture = WORLDS_DIR / "test-static" / "media" / "scenes" / "scene.png"
        picture.parent.mkdir(parents=True)
        picture.write_bytes(b"picture")

        response = TestClient(app).get("/worlds/test-static/media/scenes/scene.png")

        assert response.status_code == 200
        assert response.content == b"picture"


class TestStartup:
    """TestClient only starts the app inside a with block."""

    @pytest.fixture
    def worlds_folder(self, tmp_path, monkeypatch):
        monkeypatch.setattr("living_storyworld.storage.WORLDS_DIR", tmp_path / "worlds")
        monkeypatch.setattr("living_storyworld.settings.CONFIG_PATH", tmp_path / "config.json")
        return tmp_path / "worlds"

    def test_the_first_start_makes_a_library(self, worlds_folder, caplog):
        from living_storyworld.webapp import app

        with TestClient(app) as client:
            assert client.get("/api/health").status_code == 200
        assert list(worlds_folder.iterdir()) == []
        assert not [record for record in caplog.records if record.levelname in {"WARNING", "ERROR"}]

    def test_the_app_starts_without_the_key_its_service_needs(self, worlds_folder, caplog):
        from living_storyworld.settings import UserSettings, save_user_settings
        from living_storyworld.webapp import app

        save_user_settings(UserSettings(text_provider="gemini"))
        with TestClient(app) as client:
            assert client.get("/api/settings").json()["has_gemini_key"] is False
        assert "gemini needs an API key" in caplog.text

    def test_the_app_does_not_start_where_it_cannot_save_worlds(self, worlds_folder):
        from living_storyworld.webapp import app

        worlds_folder.write_text("A file, not a folder", encoding="utf-8")
        with pytest.raises(RuntimeError, match="Cannot write to worlds directory"), TestClient(app):
            pass


class TestHealthEndpoints:
    """Test health check endpoints."""

    def test_root_endpoint(self):
        """Root endpoint returns 200."""
        from living_storyworld.webapp import app

        client = TestClient(app)
        response = client.get("/")

        assert response.status_code == 200


class TestErrorHandling:
    """Test error handling."""

    def test_404_for_unknown_route(self):
        """Unknown routes return 404."""
        from living_storyworld.webapp import app

        client = TestClient(app)
        response = client.get("/api/nonexistent-route-xyz")

        assert response.status_code == 404


def test_other_websites_cannot_change_settings(monkeypatch):
    from unittest.mock import Mock

    from living_storyworld.webapp import app

    save = Mock()
    monkeypatch.setattr("living_storyworld.api.settings.save_user_settings", save)
    client = TestClient(app)
    for origin in ("https://example.com", "null", "http://localhost.example.com"):
        response = client.post("/api/settings/clear-keys", headers={"Origin": origin})
        assert response.status_code == 403
    save.assert_not_called()
    assert client.get("/api/health", headers={"Origin": "https://example.com"}).status_code == 200
    for headers in ({}, {"Origin": "http://127.0.0.1:8017"}):
        assert client.post("/api/settings/clear-keys", headers=headers).status_code == 200


def test_webapp_mounts_worlds_on_clean_start(tmp_path, monkeypatch):
    worlds_dir = tmp_path / "worlds"
    monkeypatch.setattr("living_storyworld.storage.WORLDS_DIR", worlds_dir)

    import living_storyworld.webapp as webapp_module

    webapp = importlib.reload(webapp_module)

    served_file = worlds_dir / "test-world" / "hello.txt"
    served_file.parent.mkdir(parents=True, exist_ok=True)
    served_file.write_text("hello", encoding="utf-8")

    client = TestClient(webapp.app)
    response = client.get("/worlds/test-world/hello.txt")

    assert response.status_code == 200
    assert response.text == "hello"


@pytest.mark.parametrize(
    "address, expected",
    [("192.168.1.20:8001", 200), ("storybox.tail1234.ts.net", 200), ("rebound.example.com", 403)],
)
def test_pages_opened_from_the_home_network_can_make_changes(address, expected):
    """A public name that matches is refused: its owner can point it at this computer."""
    from living_storyworld.webapp import app

    with patch("living_storyworld.api.settings.save_user_settings"):
        response = TestClient(app).put(
            "/api/settings", json={}, headers={"Host": address, "Origin": f"http://{address}"}
        )
    assert response.status_code == expected

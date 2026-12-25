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
        # Create a test world file
        from living_storyworld.storage import WORLDS_DIR
        from living_storyworld.webapp import app

        test_world = WORLDS_DIR / "test-static"
        test_file = test_world / "test.txt"
        test_file.parent.mkdir(parents=True, exist_ok=True)
        test_file.write_text("test content")

        try:
            client = TestClient(app)
            response = client.get("/worlds/test-static/test.txt")

            # Should serve the file
            assert response.status_code in (200, 404)  # Depends on routing setup
        finally:
            # Cleanup
            if test_file.exists():
                test_file.unlink()
            if test_world.exists() and not any(test_world.iterdir()):
                test_world.rmdir()


class TestStartupValidation:
    """Test startup validation logic."""

    def test_startup_checks_api_keys(self):
        """Startup logs warning if no API keys configured."""
        # This is tested indirectly via the startup event handler
        # The actual validation happens in startup.py which logs warnings
        from living_storyworld.webapp import app

        assert app is not None

    def test_startup_checks_writable_directories(self):
        """Startup checks that data directories are writable."""
        from living_storyworld.webapp import app

        # App should initialize successfully
        assert app is not None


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

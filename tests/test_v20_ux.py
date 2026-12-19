"""v2.0 UX tests: theme/sidebar/search/shortcuts surfaces exist and endpoints feed them."""
from __future__ import annotations


def test_ui_surfaces_present():
    from pathlib import Path

    html = (Path(__file__).parent.parent / "frontend" / "index.html").read_text(encoding="utf-8")
    js = (Path(__file__).parent.parent / "frontend" / "app.js").read_text(encoding="utf-8")
    css = (Path(__file__).parent.parent / "frontend" / "styles.css").read_text(encoding="utf-8")

    # Theme
    assert 'id="btn-theme-toggle"' in html
    assert "crucible-theme" in html  # pre-paint script
    assert "html.light" in css
    assert "toggleTheme" in js
    # Sidebar mirrors all tabs + persists
    for tab in ["linter", "miner", "playtest", "connect", "setbuilder", "archive", "benchmark"]:
        assert f'id="side-btn-{tab}"' in html
    assert "toggleSidebar" in js and "crucible-sidebar" in js
    # Shortcuts + global search
    assert 'id="shortcuts-modal"' in html and 'id="global-search-modal"' in html
    assert 'e.key === "/"' in js and 'e.key === "?"' in js
    assert "runGlobalSearch" in js
    assert "/api/sets/search" in js and "/api/archive?q=" in js
    # Sidebar sync inside switchTab
    assert "side-btn-" in js and "sideBtn" in js


def test_search_endpoints_feed_global_search():
    from fastapi.testclient import TestClient
    from backend.main import app

    c = TestClient(app, raise_server_exceptions=False)
    rounds = c.get("/api/sets/search", params={"q": "kubrick"}).json()
    archive = c.get("/api/archive", params={"q": "kubrick"}).json()
    assert rounds["total"] >= 1
    assert archive["total"] >= 1
    assert c.get("/openapi.json").json()["info"]["version"].startswith("2.0")

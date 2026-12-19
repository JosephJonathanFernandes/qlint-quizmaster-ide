"""v2.0.1 regression: add-team endpoint must accept {new_name} only (host console contract)."""
from __future__ import annotations


def test_add_team_accepts_new_name_only():
    from fastapi.testclient import TestClient
    from backend.main import app
    from backend.show_night import ShowNightEngine
    import tempfile, pathlib

    # Isolated engine to avoid touching the real show_night DB file state.
    import backend.main as main_mod
    original = main_mod.show_night
    tmp = pathlib.Path(tempfile.mkdtemp()) / "show.sqlite3"
    main_mod.show_night = ShowNightEngine(db_path=tmp)
    try:
        c = TestClient(app, raise_server_exceptions=False)
        sid = c.post("/api/shownight/sessions", json={"set_name": "R", "title": "T", "teams": ["Alpha"]}).json()["id"]

        # Exactly what the host console sends:
        r = c.post(f"/api/shownight/sessions/{sid}/teams", json={"new_name": "Gamma"})
        assert r.status_code == 200, r.text
        assert "Gamma" in r.json()["teams"]

        r = c.post(f"/api/shownight/sessions/{sid}/teams/rename", json={"old_name": "Gamma", "new_name": "Gamma Prime"})
        assert r.status_code == 200
        body = r.json()
        assert "Gamma Prime" in body["teams"] and "Gamma" not in body["teams"]

        # Missing new_name is still a clean 422 (not a 500).
        r = c.post(f"/api/shownight/sessions/{sid}/teams", json={})
        assert r.status_code == 422
    finally:
        main_mod.show_night = original

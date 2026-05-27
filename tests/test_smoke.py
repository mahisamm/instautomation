"""Smoke tests — confirm imports + config validation work end-to-end."""

import importlib


def test_imports():
    for mod in [
        "src.config",
        "src.logger",
        "src.state",
        "src.drive_watcher",
        "src.content_analyzer",
        "src.trend_research",
        "src.caption_generator",
        "src.time_optimizer",
        "src.profile_optimizer",
        "src.whatsapp_approval",
        "src.instagram_publisher",
        "src.analytics_logger",
        "src.orchestrator",
    ]:
        importlib.import_module(mod)


def test_state_init(tmp_path, monkeypatch):
    import src.state as st
    monkeypatch.setattr(st, "DB_PATH", tmp_path / "t.db")
    st.init_db()
    assert not st.is_seen("nonexistent")
    st.mark_seen("abc", "x.jpg", "image/jpeg")
    assert st.is_seen("abc")

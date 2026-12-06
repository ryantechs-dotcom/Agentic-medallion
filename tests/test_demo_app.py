"""Streamlit AppTest checks for the demo app (no model, snapshot, network or results needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

from medrag_demo import workspace  # noqa: E402

DEMO = Path(__file__).resolve().parents[1] / "src" / "medrag_demo"
TIMEOUT = 60


def page(name: str) -> AppTest:
    return AppTest.from_file(str(DEMO / "pages" / name), default_timeout=TIMEOUT)


def test_app_offline_no_exceptions():
    at = AppTest.from_file(str(DEMO / "app.py"), default_timeout=TIMEOUT).run()
    assert not at.exception
    assert not at.error


def test_connect_page_upload_tmp_workspace(tmp_path):
    ws = workspace.load_files(tmp_path / "ws", [("patients.csv", b"id,gender\n1,F\n2,M\n")])
    at = page("1_connect.py")
    at.session_state["workspace"] = ws
    at.run()
    assert not at.exception
    assert not at.error
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Tables"] == "1"
    assert metrics["Columns"] == "2"


def test_review_page_without_specs_shows_hint():
    at = page("4_review.py").run()
    assert not at.exception
    assert any("Run the mapping agent first" in info.value for info in at.info)


@pytest.mark.parametrize("name", ["2_rag.py", "3_map.py"])
def test_pages_without_workspace_show_hint(name):
    at = page(name).run()
    assert not at.exception
    assert not at.error
    assert at.info

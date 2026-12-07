"""Tests for AiiDAlab Jupyter server detection."""

import json
from unittest import mock

from aiida_mcp import aiidalab

ANY_SERVER = {
    "url": "http://localhost:8888/",
    "token": "abc123",
    "root_dir": "/home/user/notebooks",
    "pid": 111,
    "version": "2.16.0",
}

AIIDALAB_SERVER = {**ANY_SERVER, "root_dir": "/home/aiida/.aiidalab"}


def _patch_servers(servers):
    return mock.patch(
        "jupyter_server.serverapp.list_running_servers", return_value=servers
    )


def test_get_status_reports_not_running_when_no_servers():
    """No running Jupyter server means running is False."""
    with _patch_servers([]):
        assert aiidalab.get_status() == {"running": False}


def test_get_status_falls_back_to_sole_server():
    """A single running server is reported even if its root_dir isn't named aiidalab."""
    with _patch_servers([ANY_SERVER]):
        result = aiidalab.get_status()

    assert result["running"] is True
    assert result["url"] == "http://localhost:8888/?token=abc123"
    assert result["root_dir"] == "/home/user/notebooks"


def test_get_status_matches_aiidalab_root_dir():
    """A server whose root_dir mentions aiidalab is reported as running."""
    with _patch_servers([AIIDALAB_SERVER]):
        result = aiidalab.get_status()

    assert result["running"] is True
    assert result["pid"] == 111
    assert result["root_dir"] == "/home/aiida/.aiidalab"


def test_get_status_prefers_aiidalab_match_among_several():
    """Among several servers, only the aiidalab-matching one is reported."""
    other = {**ANY_SERVER, "root_dir": "/home/other/work"}
    with _patch_servers([other, AIIDALAB_SERVER]):
        result = aiidalab.get_status()

    assert result["running"] is True
    assert "ambiguous" not in result
    assert result["root_dir"] == "/home/aiida/.aiidalab"


def test_get_status_reports_ambiguous_for_multiple_unmatched_servers():
    """Multiple servers with no aiidalab match are reported as ambiguous."""
    other = {**ANY_SERVER, "root_dir": "/home/other/work"}
    with _patch_servers([ANY_SERVER, other]):
        result = aiidalab.get_status()

    assert result["running"] is True
    assert result["ambiguous"] is True
    assert len(result["servers"]) == 2


def test_get_status_reports_unavailable_without_jupyter_server():
    """If jupyter_server is not installed, get_status reports an error."""
    with mock.patch.dict("sys.modules", {"jupyter_server.serverapp": None}):
        result = aiidalab.get_status()

    assert result["running"] is False
    assert "jupyter_server" in result["error"]


def _make_app(
    apps_dir, slug, *, notebooks_subdir=True, page_names=("main", "history"), title=None
):
    app_dir = apps_dir / slug
    pages_dir = app_dir / "notebooks" if notebooks_subdir else app_dir
    pages_dir.mkdir(parents=True)
    for name in page_names:
        (pages_dir / f"{name}.ipynb").write_text("{}")
    if title is not None:
        (app_dir / "metadata.json").write_text(json.dumps({"title": title}))
    return app_dir


def test_list_apps_reports_error_when_no_server_running():
    """list_apps surfaces an error instead of apps when no server is running."""
    with _patch_servers([]):
        result = aiidalab.list_apps()

    assert result["apps"] == []
    assert "error" in result


def test_list_apps_reports_error_when_ambiguous(tmp_path):
    """list_apps surfaces an error instead of apps when the server is ambiguous."""
    server_a = {**ANY_SERVER, "root_dir": str(tmp_path / "one")}
    server_b = {**ANY_SERVER, "root_dir": str(tmp_path / "two")}
    with _patch_servers([server_a, server_b]):
        result = aiidalab.list_apps()

    assert result["apps"] == []
    assert "error" in result


def test_list_apps_reports_no_apps_without_apps_directory(tmp_path):
    """list_apps reports no apps when root_dir has no apps/ subdirectory."""
    server = {**AIIDALAB_SERVER, "root_dir": str(tmp_path)}
    with _patch_servers([server]):
        result = aiidalab.list_apps()

    assert result == {"apps": []}


def test_list_apps_reports_pages_and_title_for_each_app(tmp_path):
    """list_apps reports slug, title and available pages for each installed app."""
    apps_dir = tmp_path / "apps"
    _make_app(apps_dir, "cif2j", title="CIF2J")
    _make_app(apps_dir, "home", notebooks_subdir=False, page_names=("start",))

    server = {**AIIDALAB_SERVER, "root_dir": str(tmp_path)}
    with _patch_servers([server]):
        result = aiidalab.list_apps()

    apps_by_slug = {app["slug"]: app for app in result["apps"]}
    assert apps_by_slug["cif2j"] == {
        "slug": "cif2j",
        "title": "CIF2J",
        "has_main_page": True,
        "has_history_page": True,
    }
    assert apps_by_slug["home"] == {
        "slug": "home",
        "title": "home",
        "has_main_page": True,
        "has_history_page": False,
    }


def test_get_url_reports_error_when_no_server_running():
    """get_url reports an error when no server is running."""
    with _patch_servers([]):
        result = aiidalab.get_url()

    assert "error" in result


def test_get_url_reports_error_when_ambiguous(tmp_path):
    """get_url reports an error when the server is ambiguous."""
    server_a = {**ANY_SERVER, "root_dir": str(tmp_path / "one")}
    server_b = {**ANY_SERVER, "root_dir": str(tmp_path / "two")}
    with _patch_servers([server_a, server_b]):
        result = aiidalab.get_url()

    assert "error" in result


def test_get_url_rejects_invalid_page():
    """get_url rejects a page value other than main or history."""
    result = aiidalab.get_url(app="cif2j", page="resources")
    assert "error" in result


def test_get_url_rejects_process_params_without_history_page():
    """get_url rejects process_uuid/process_pk unless app is set and page is history."""
    assert "error" in aiidalab.get_url(process_uuid="abc")
    assert "error" in aiidalab.get_url(app="cif2j", page="main", process_uuid="abc")


def test_get_url_builds_home_url(tmp_path):
    """get_url with no app builds a home page URL, preserving the token."""
    apps_dir = tmp_path / "apps"
    _make_app(apps_dir, "home", notebooks_subdir=False, page_names=("start",))

    server = {**AIIDALAB_SERVER, "root_dir": str(tmp_path)}
    with _patch_servers([server]):
        result = aiidalab.get_url()

    assert (
        result["url"] == "http://localhost:8888/apps/apps/home/start.ipynb?token=abc123"
    )


def test_get_url_errors_when_home_app_missing(tmp_path):
    """get_url reports an error if the home app isn't installed."""
    (tmp_path / "apps").mkdir()
    server = {**AIIDALAB_SERVER, "root_dir": str(tmp_path)}
    with _patch_servers([server]):
        result = aiidalab.get_url()

    assert "error" in result


def test_get_url_builds_app_main_page_url(tmp_path):
    """get_url with an app and page='main' builds a URL to that app's main page."""
    apps_dir = tmp_path / "apps"
    _make_app(apps_dir, "cif2j")

    server = {**AIIDALAB_SERVER, "root_dir": str(tmp_path)}
    with _patch_servers([server]):
        result = aiidalab.get_url(app="cif2j", page="main")

    assert result["url"] == (
        "http://localhost:8888/apps/apps/cif2j/notebooks/main.ipynb?token=abc123"
    )


def test_get_url_errors_for_unknown_app():
    """get_url reports an error for an app slug that isn't installed."""
    with _patch_servers([AIIDALAB_SERVER]):
        result = aiidalab.get_url(app="does-not-exist")

    assert "error" in result


def test_get_url_errors_when_app_has_no_such_page(tmp_path):
    """get_url reports an error if the app has no page of the requested kind."""
    apps_dir = tmp_path / "apps"
    _make_app(apps_dir, "cif2j", page_names=("main",))

    server = {**AIIDALAB_SERVER, "root_dir": str(tmp_path)}
    with _patch_servers([server]):
        result = aiidalab.get_url(app="cif2j", page="history")

    assert "error" in result


def test_get_url_builds_history_url_with_process_uuid(tmp_path):
    """get_url appends a uuid query parameter when process_uuid is given."""
    apps_dir = tmp_path / "apps"
    _make_app(apps_dir, "cif2j")

    server = {**AIIDALAB_SERVER, "root_dir": str(tmp_path)}
    with _patch_servers([server]):
        result = aiidalab.get_url(app="cif2j", page="history", process_uuid="abc-123")

    assert result["url"] == (
        "http://localhost:8888/apps/apps/cif2j/notebooks/history.ipynb"
        "?token=abc123&uuid=abc-123"
    )


def test_get_url_builds_history_url_with_process_pk(tmp_path):
    """get_url appends a pk query parameter when process_pk is given."""
    apps_dir = tmp_path / "apps"
    _make_app(apps_dir, "cif2j")

    server = {**AIIDALAB_SERVER, "root_dir": str(tmp_path)}
    with _patch_servers([server]):
        result = aiidalab.get_url(app="cif2j", page="history", process_pk=42)

    assert result["url"] == (
        "http://localhost:8888/apps/apps/cif2j/notebooks/history.ipynb"
        "?token=abc123&pk=42"
    )

"""Detection of a locally running AiiDAlab Jupyter server.

Assumes the MCP server runs as the same user and in the same Python
environment as the AiiDAlab Jupyter server, e.g. started by the container's
entrypoint script alongside it.
"""

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

# AiiDAlab apps are installed under <root_dir>/apps/<slug>/. Page layout isn't
# standardised: the "home" app keeps its notebooks at its root (start.ipynb),
# while most other apps nest them under notebooks/ (e.g. main.ipynb,
# history.ipynb). Candidates are checked in order, relative to the app dir.
_MAIN_PAGE_CANDIDATES = ("notebooks/main.ipynb", "main.ipynb", "start.ipynb")
_HISTORY_PAGE_CANDIDATES = ("notebooks/history.ipynb", "history.ipynb")
_HOME_APP_SLUG = "home"


def get_status() -> dict[str, Any]:
    """Report whether an AiiDAlab server is running locally, and its URL.

    Returns
    -------
    dict[str, Any]
        Whether a server is running and, if so, its URL (with access token),
        pid, root directory and version. If several candidate servers are
        running and none is clearly AiiDAlab, ``ambiguous`` is True and
        ``servers`` lists all of them instead.
    """
    try:
        from jupyter_server.serverapp import list_running_servers
    except ImportError:
        return {"running": False, "error": "jupyter_server is not installed"}

    servers = list(list_running_servers())
    if not servers:
        return {"running": False}

    matches = [s for s in servers if "aiidalab" in s.get("root_dir", "").lower()]
    if not matches:
        # None matched by working directory; fall back to whatever is running.
        # In an AiiDAlab container there is normally only one Jupyter server.
        matches = servers

    if len(matches) > 1:
        return {
            "running": True,
            "ambiguous": True,
            "servers": [_server_summary(server) for server in matches],
        }

    return {"running": True, **_server_summary(matches[0])}


def _server_summary(server: dict[str, Any]) -> dict[str, Any]:
    token = server.get("token")
    url = server["url"]
    return {
        "url": f"{url}?token={token}" if token else url,
        "pid": server.get("pid"),
        "root_dir": server.get("root_dir"),
        "version": server.get("version"),
    }


def _apps_root(root_dir: str) -> Path:
    return Path(root_dir) / "apps"


def _app_title(app_dir: Path) -> str:
    metadata_path = app_dir / "metadata.json"
    try:
        metadata = json.loads(metadata_path.read_text())
    except (OSError, ValueError):
        return app_dir.name
    title = metadata.get("title")
    return title if isinstance(title, str) else app_dir.name


def _find_page(app_dir: Path, candidates: tuple[str, ...]) -> str | None:
    for relative_path in candidates:
        if (app_dir / relative_path).is_file():
            return relative_path
    return None


def list_apps() -> dict[str, Any]:
    """List installed AiiDAlab apps and which pages they have.

    Returns
    -------
    dict[str, Any]
        A summary of each app installed under the detected server's apps
        directory: its slug, title, and whether it has a main page and/or a
        history page. If no server is running, or several candidate servers
        are running and none is clearly AiiDAlab, an ``error`` explains why
        no apps could be listed.
    """
    status = get_status()
    if not status.get("running"):
        return {"apps": [], "error": status.get("error", "no AiiDAlab server detected")}
    if status.get("ambiguous"):
        return {
            "apps": [],
            "error": "ambiguous AiiDAlab server; cannot determine apps directory",
        }

    apps_dir = _apps_root(status["root_dir"])
    if not apps_dir.is_dir():
        return {"apps": []}

    apps = []
    for app_dir in sorted(p for p in apps_dir.iterdir() if p.is_dir()):
        has_main = _find_page(app_dir, _MAIN_PAGE_CANDIDATES) is not None
        has_history = _find_page(app_dir, _HISTORY_PAGE_CANDIDATES) is not None
        apps.append(
            {
                "slug": app_dir.name,
                "title": _app_title(app_dir),
                "has_main_page": has_main,
                "has_history_page": has_history,
            }
        )
    return {"apps": apps}


def _validate_url_args(
    app: str | None, page: str, process_uuid: str | None, process_pk: int | None
) -> str | None:
    if page not in ("main", "history"):
        return "page must be 'main' or 'history'"
    wants_process = process_uuid is not None or process_pk is not None
    if wants_process and (app is None or page != "history"):
        return "process_uuid/process_pk are only valid with app set and page='history'"
    return None


def _resolve_page_path(
    root_dir: str, app: str | None, page: str
) -> tuple[str | None, str | None]:
    """Return the page's path relative to the apps directory, or an error."""
    if app is None:
        home_dir = _apps_root(root_dir) / _HOME_APP_SLUG
        relative_page = _find_page(home_dir, _MAIN_PAGE_CANDIDATES)
        if relative_page is None:
            return None, "AiiDAlab home app not found"
        return f"{_HOME_APP_SLUG}/{relative_page}", None

    app_dir = _apps_root(root_dir) / app
    if not app_dir.is_dir():
        return None, f"no AiiDAlab app installed with slug {app!r}"
    candidates = _MAIN_PAGE_CANDIDATES if page == "main" else _HISTORY_PAGE_CANDIDATES
    relative_page = _find_page(app_dir, candidates)
    if relative_page is None:
        return None, f"app {app!r} has no {page} page"
    return f"{app}/{relative_page}", None


def get_url(
    app: str | None = None,
    page: str = "main",
    process_uuid: str | None = None,
    process_pk: int | None = None,
) -> dict[str, Any]:
    """Build a URL to the AiiDAlab home page, or an app's main or history page.

    Parameters
    ----------
    app : str or None
        Slug of an installed app, as shown by list_apps. If None, builds a
        URL to the AiiDAlab home page instead.
    page : str
        Either "main" or "history". Ignored when app is None.
    process_uuid : str or None
        If given, scopes the history page to this process by appending it as
        a ``uuid`` query parameter. Only valid together with page="history".
        Only takes effect if the target app's history page was built to read
        this parameter; it is not a built-in AiiDAlab mechanism.
    process_pk : int or None
        Like process_uuid, but appended as a ``pk`` query parameter instead.
        Ignored if process_uuid is also given.

    Returns
    -------
    dict[str, Any]
        The built URL (with access token and any process query parameters),
        or an error explaining why it could not be built.
    """
    error = _validate_url_args(app, page, process_uuid, process_pk)
    if error is not None:
        return {"error": error}

    status = get_status()
    if not status.get("running"):
        return {"error": status.get("error", "no AiiDAlab server detected")}
    if status.get("ambiguous"):
        return {"error": "ambiguous AiiDAlab server; cannot build URL"}

    relative_path, error = _resolve_page_path(status["root_dir"], app, page)
    if error is not None:
        return {"error": error}

    parsed = urlsplit(status["url"])
    query = parse_qs(parsed.query)
    if process_uuid is not None:
        query["uuid"] = [process_uuid]
    elif process_pk is not None:
        query["pk"] = [str(process_pk)]

    path = f"{parsed.path.rstrip('/')}/apps/apps/{relative_path}"
    flat_query = {key: values[0] for key, values in query.items()}
    url = urlunsplit((parsed.scheme, parsed.netloc, path, urlencode(flat_query), ""))
    return {"url": url}

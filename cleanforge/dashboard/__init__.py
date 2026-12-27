"""CleanForge dashboard assembly."""
from __future__ import annotations

from pathlib import Path
from typing import Any


def _import_sections():
    from .sections import render_all_sections
    return render_all_sections


def _import_explorer():
    from .explorer import render_scripts
    return render_scripts


from .assets import CSS  # noqa: E402


def render_html(payload: dict[str, Any]) -> str:
    """Return the complete standalone HTML document."""
    render_all_sections = _import_sections()
    render_scripts = _import_explorer()
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en" data-theme="dark">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        "<title>CleanForge — Forensic Data Audit</title>\n"
        f"<style>\n{CSS}\n</style>\n"
        "</head>\n"
        "<body>\n"
        f"{render_all_sections(payload)}\n"
        f"{render_scripts(payload.get('audit_events', []))}\n"
        "</body>\n"
        "</html>\n"
    )


def render_dashboard(payload: dict[str, Any], path: str | Path) -> Path:
    """Write the standalone dashboard HTML to `path`."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_html(payload), encoding="utf-8")
    return path

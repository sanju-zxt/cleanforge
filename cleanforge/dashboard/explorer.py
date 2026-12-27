"""Vanilla JS interactivity for the CleanForge forensic dashboard.

Reads cleaner.js from disk to avoid Python string-escaping fragility.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_HERE = Path(__file__).resolve().parent


def _read_js(name: str) -> str:
    return (_HERE / name).read_text(encoding="utf-8")


def _safe_json(obj: Any) -> str:
    return json.dumps(obj, default=str, ensure_ascii=False).replace("</", "<\\/")


def explorer_script(events: list[dict], page_size: int = 25) -> str:
    """Return JS body for the cell-level audit explorer (no <script> tag)."""
    payload = _safe_json(events)
    return f"""
(function () {{
  "use strict";
  const EVENTS = {payload};
  const PAGE = {int(page_size)};
  const $ = id => document.getElementById(id);
  const q = $('q'), stage = $('stage'), action = $('action'), body = $('auditBody');
  const info = $('pageInfo'), prev = $('prev'), next = $('next');
  if (!body || !q || !stage || !action) return;

  function esc(v) {{
    return String(v == null ? '' : v).replace(/[&<>"']/g, function (c) {{
      return {{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[c];
    }});
  }}
  function short(v, n) {{
    const s = String(v == null ? '' : v);
    return s.length > n ? s.slice(0, n - 1) + '\\u2026' : s;
  }}
  let page = 0;
  function render() {{
    const needle = q.value.toLowerCase().trim();
    const st = stage.value, ac = action.value;
    const rows = EVENTS.filter(function (e) {{
      if (st && e.stage !== st) return false;
      if (ac && e.action !== ac) return false;
      if (!needle) return true;
      return [e.rule, e.column, e.row_id, e.before, e.after, e.detail]
        .some(function (v) {{ return String(v == null ? '' : v).toLowerCase().includes(needle); }});
    }});
    const pages = Math.max(1, Math.ceil(rows.length / PAGE));
    if (page >= pages) page = pages - 1;
    if (page < 0) page = 0;
    const slice = rows.slice(page * PAGE, page * PAGE + PAGE);
    body.innerHTML = slice.map(function (e) {{
      const cls = 'action-pill action-' + String(e.action || 'fixed').replace(/[^a-z_]/gi, '');
      return '<tr title="' + esc(e.detail) + '">' +
        '<td class="mono">' + esc(short(e.stage, 18)) + '</td>' +
        '<td>' + esc(short(e.rule, 28)) + '</td>' +
        '<td class="mono">' + esc(short(e.column, 26)) + '</td>' +
        '<td class="mono">' + esc(short(e.row_id, 20)) + '</td>' +
        '<td class="muted">' + esc(short(e.before, 34)) + '</td>' +
        '<td>' + esc(short(e.after, 34)) + '</td>' +
        '<td class="mono">' + Number(e.confidence == null ? 1 : e.confidence).toFixed(2) + '</td>' +
        '<td><span class="' + cls + '">' + esc(short(e.action, 18)) + '</span></td></tr>';
    }}).join('') || '<tr><td colspan="8" class="muted">No matching audit events</td></tr>';
    if (info) info.textContent = rows.length.toLocaleString() + ' matching events \\u00b7 page ' + (page + 1) + ' / ' + pages;
    if (prev) prev.disabled = page <= 0;
    if (next) next.disabled = page >= pages - 1;
  }}
  [q, stage, action].forEach(function (el) {{
    el.addEventListener('input', function () {{ page = 0; render(); }});
    el.addEventListener('change', function () {{ page = 0; render(); }});
  }});
  if (prev) prev.addEventListener('click', function () {{ if (page > 0) {{ page--; render(); }} }});
  if (next) next.addEventListener('click', function () {{ page++; render(); }});
  render();

  document.addEventListener('keydown', function (ev) {{
    if (ev.key !== '/' || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const tag = (document.activeElement && document.activeElement.tagName || '').toLowerCase();
    if (tag === 'input' || tag === 'textarea' || tag === 'select') return;
    ev.preventDefault();
    q.focus();
  }};
}})();
"""


def interactive_script() -> str:
    """Return JS body for theme toggle and KPI count-up (no <script> tag)."""
    return """
(function () {
  "use strict";
  var root = document.documentElement;
  var btn = document.getElementById('btnTheme');
  var STORE = 'cf-theme';
  function apply(theme) {
    root.setAttribute('data-theme', theme);
    if (btn) btn.setAttribute('aria-label', theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme');
  }
  try {
    var saved = localStorage.getItem(STORE);
    if (saved === 'light' || saved === 'dark') apply(saved);
  } catch (e) {}
  if (btn) btn.addEventListener('click', function () {
    var next = root.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
    apply(next);
    try { localStorage.setItem(STORE, next); } catch (e) {}
  });

  function animate(el) {
    var raw = el.getAttribute('data-count');
    var num = Number(raw);
    if (!isFinite(num)) return;
    var prefix = el.getAttribute('data-prefix') || '';
    var suffix = el.getAttribute('data-suffix') || '';
    var decimals = parseInt(el.getAttribute('data-decimals') || '0', 10);
    var finalText = el.textContent;
    var start = null, duration = 900;
    function fmt(v) {
      return prefix + (decimals > 0 ? v.toFixed(decimals) : Math.round(v).toLocaleString()) + suffix;
    }
    function step(ts) {
      if (start === null) start = ts;
      var p = Math.min(1, (ts - start) / duration);
      var eased = 1 - Math.pow(1 - p, 3);
      el.textContent = fmt(num * eased);
      if (p < 1) requestAnimationFrame(step);
      else el.textContent = finalText;
    }
    if (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    if (typeof requestAnimationFrame === 'function') requestAnimationFrame(step);
  }

  var counters = Array.prototype.slice.call(document.querySelectorAll('.kpi-value[data-count]'));
  if ('IntersectionObserver' in window && counters.length) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) { animate(entry.target); io.unobserve(entry.target); }
      });
    }, { threshold: 0.4 });
    counters.forEach(function (el) { io.observe(el); });
  } else {
    counters.forEach(animate);
  }
})();
"""


def cleaner_script() -> str:
    """Return the JS body for the client-side CSV cleaner (reads cleaner.js)."""
    return _read_js('cleaner.js')


def render_scripts(events: list[dict]) -> str:
    """Return all scripts wrapped in a single <script> tag."""
    body = explorer_script(events) + "\n" + interactive_script() + "\n" + cleaner_script()
    return "<script>\n" + body.replace("</script", "<\\/script") + "\n</script>"

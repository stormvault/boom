"""Self-contained Portable Luminous Runtime (`portable_v1`, ~12 KB)."""

from __future__ import annotations

LUMI_TOKEN_NAMES: tuple[str, ...] = (
    "--ff-sans",
    "--ff-mono",
    "--surface",
    "--surface-dim",
    "--surface-bright",
    "--surface-container",
    "--surface-container-high",
    "--on-surface",
    "--on-surface-variant",
    "--on-surface-low",
    "--primary",
    "--accent-container",
    "--error",
    "--outline",
    "--stroke-default",
    "--chart-1",
    "--chart-3",
    "--chart-9",
    "--chart-10",
    "--spacing-xs",
    "--spacing-s",
    "--spacing-m",
    "--spacing-l",
    "--spacing-xl",
    "--r-m",
    "--r-l",
    "--r-container",
    "--r-full",
)

LUMI_CLASS_NAMES: tuple[str, ...] = (
    ".lumi-headline-m",
    ".lumi-headline-s",
    ".lumi-body-m",
    ".lumi-body-s",
    ".lumi-body-s-emphasized",
    ".lumi-caption",
    ".lumi-code",
    ".lumi-btn",
    ".lumi-btn--tonal",
    ".lumi-btn--small",
    ".lumi-chip",
    ".lumi-segmented-group",
    ".lumi-segmented-btn",
)

_GOOGLE_FONTS_IMPORT = (
    "@import url('https://fonts.googleapis.com/css2?"
    "family=Google+Sans+Flex:wght@300..700&"
    "family=Google+Sans+Code:ital,wght@0,400..650;1,400&display=swap');\n"
)

_CSP_ONLINE = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline' https://fonts.googleapis.com; "
    "font-src data: https://fonts.gstatic.com; "
    "img-src data: blob:; "
    "form-action 'none'; "
    "base-uri 'none'; "
    "object-src 'none'; "
    "child-src 'none'; "
    "frame-src 'none'; "
    "worker-src 'none'"
)

_CSP_OFFLINE = (
    "default-src 'none'; "
    "script-src 'unsafe-inline'; "
    "style-src 'unsafe-inline'; "
    "font-src data:; "
    "img-src data: blob:; "
    "form-action 'none'; "
    "base-uri 'none'; "
    "object-src 'none'; "
    "child-src 'none'; "
    "frame-src 'none'; "
    "worker-src 'none'"
)

_DARK_TOKENS_BLOCK = """\
  color-scheme: dark;
  --surface: #0f0f0f;
  --surface-dim: #141414;
  --surface-bright: #1c1c1c;
  --surface-container: #141414;
  --surface-container-high: #1c1c1c;
  --on-surface: #e0e0e0;
  --on-surface-variant: rgba(255, 255, 255, 0.55);
  --on-surface-low: rgba(255, 255, 255, 0.12);
  --primary: #9dd2ff;
  --accent-container: #192967;
  --error: #ff4c45;
  --outline: #9a9b9c;
  --stroke-default: #2d2f38;
  --chart-1: #9dd2ff;
  --chart-3: #50e389;
  --chart-9: #d9ceff;
  --chart-10: #ffa6d7;"""

_PORTABLE_CSS_TEMPLATE = """\
{font_import}:root {{
  color-scheme: light;
  --ff-sans: {ff_sans};
  --ff-mono: {ff_mono};
  --surface: #fdfcfc;
  --surface-dim: #f2f0f0;
  --surface-bright: #ffffff;
  --surface-container: #f2f0f0;
  --surface-container-high: #e6e6e6;
  --on-surface: #000000;
  --on-surface-variant: rgba(0, 0, 0, 0.62);
  --on-surface-low: rgba(0, 0, 0, 0.08);
  --primary: #3186ff;
  --accent-container: #dcf1ff;
  --error: #de2d29;
  --outline: #727676;
  --stroke-default: #e3e3e3;
  --chart-1: #2575fc;
  --chart-3: #228a49;
  --chart-9: #705ec2;
  --chart-10: #c84288;
  --spacing-xs: 4px;
  --spacing-s: 8px;
  --spacing-m: 12px;
  --spacing-l: 16px;
  --spacing-xl: 20px;
  --r-m: 16px;
  --r-l: 24px;
  --r-container: 40px;
  --r-full: 999px;
}}
:root[data-theme="dark"] {{
{dark_tokens}
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{dark_tokens}
  }}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html:not(.is-embedded),
html:not(.is-embedded) body {{
  overflow-y: auto;
  background: var(--surface);
  color: var(--on-surface);
  margin: 0;
  padding: 24px 16px;
  font-family: var(--ff-sans);
  -webkit-font-smoothing: antialiased;
}}
html.is-embedded,
html.is-embedded body {{
  overflow-y: hidden;
  background: transparent;
  color: var(--on-surface);
  margin: 0;
  padding: 0;
  font-family: var(--ff-sans);
  -webkit-font-smoothing: antialiased;
}}
.widget-container {{
  width: 100%;
  max-width: 708px;
  margin: 0 auto;
  min-height: 280px;
  overflow-x: hidden;
  display: flex;
  flex-direction: column;
  gap: var(--spacing-m);
  color: var(--on-surface);
}}
svg text {{ stroke: none; paint-order: fill; }}
.lumi-headline-m {{
  font-family: var(--ff-sans);
  font-size: 24px;
  line-height: 28px;
  font-weight: 380;
  margin: 0;
}}
.lumi-headline-s {{
  font-family: var(--ff-sans);
  font-size: 20px;
  line-height: 24px;
  font-weight: 470;
  margin: 0;
}}
.lumi-body-m {{
  font-family: var(--ff-sans);
  font-size: 15px;
  line-height: 20px;
  font-weight: 400;
}}
.lumi-body-s {{
  font-family: var(--ff-sans);
  font-size: 13px;
  line-height: 17px;
  font-weight: 400;
}}
.lumi-body-s-emphasized {{
  font-family: var(--ff-sans);
  font-size: 13px;
  line-height: 17px;
  font-weight: 540;
  font-variant-numeric: tabular-nums;
}}
.lumi-caption {{
  font-family: var(--ff-mono);
  font-style: italic;
  font-size: 13px;
  line-height: 20px;
  font-weight: 400;
}}
.lumi-code {{
  font-family: var(--ff-mono);
  font-size: 15px;
  line-height: 20px;
  font-weight: 400;
}}
.lumi-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--spacing-s);
  min-height: 36px;
  padding: 0 18px;
  font-family: var(--ff-sans);
  font-size: 14px;
  font-weight: 500;
  line-height: 20px;
  color: var(--on-surface);
  background: var(--surface-bright);
  border: 1px solid var(--stroke-default);
  border-radius: var(--r-full);
  cursor: pointer;
  user-select: none;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}}
.lumi-btn:hover {{ background: var(--surface-container-high); }}
.lumi-btn--tonal {{
  background: var(--surface-dim);
  border-color: transparent;
}}
.lumi-btn--small {{
  min-height: 32px;
  padding: 0 14px;
  font-size: 13px;
}}
.lumi-btn.is-active,
.lumi-btn.active,
.lumi-btn[aria-pressed="true"],
.lumi-btn[aria-checked="true"],
.lumi-btn[aria-selected="true"] {{
  background: var(--accent-container);
  border-color: var(--primary);
  color: var(--on-surface);
  font-weight: 600;
}}
.lumi-chip {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: var(--spacing-xs);
  min-height: 32px;
  padding: 0 14px;
  font-family: var(--ff-sans);
  font-size: 13px;
  font-weight: 500;
  line-height: 18px;
  color: var(--on-surface);
  background: var(--surface-dim);
  border: 1px solid transparent;
  border-radius: var(--r-full);
  cursor: pointer;
  user-select: none;
  transition: background-color 150ms ease, border-color 150ms ease, color 150ms ease;
}}
.lumi-chip:hover {{ background: var(--surface-container-high); }}
.lumi-chip.is-active,
.lumi-chip.active,
.lumi-chip[aria-pressed="true"],
.lumi-chip[aria-checked="true"],
.lumi-chip[aria-selected="true"] {{
  background: var(--accent-container);
  border-color: var(--primary);
  color: var(--on-surface);
  font-weight: 600;
}}
.lumi-segmented-group {{
  display: flex;
  background: var(--surface-container);
  padding: 4px;
  border-radius: var(--r-full);
  gap: 4px;
}}
.lumi-segmented-btn {{
  flex: 1 1 0%;
  min-height: 34px;
  padding: 6px 14px;
  border: 1px solid transparent;
  border-radius: var(--r-full);
  background: transparent;
  font-family: var(--ff-sans);
  font-size: 14px;
  font-weight: 500;
  color: var(--on-surface-variant);
  cursor: pointer;
  transition: background-color 160ms ease, color 160ms ease, border-color 160ms ease;
}}
.lumi-segmented-btn.is-active,
.lumi-segmented-btn.active,
.lumi-segmented-btn[aria-selected="true"],
.lumi-segmented-btn[aria-pressed="true"] {{
  background: var(--surface-bright);
  color: var(--on-surface);
  border-color: var(--stroke-default);
  font-weight: 600;
}}
.lumi-btn:focus-visible,
.lumi-chip:focus-visible,
.lumi-segmented-btn:focus-visible,
[role="button"]:focus-visible {{
  outline: 2px solid var(--primary);
  outline-offset: 2px;
}}
.boom-sr-only {{
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}}
@media (forced-colors: active) {{
  .lumi-btn,
  .lumi-chip,
  .lumi-segmented-group,
  .lumi-segmented-btn {{
    border: 1px solid ButtonBorder;
    background: Canvas;
    color: CanvasText;
  }}
  .lumi-btn.is-active,
  .lumi-btn[aria-pressed="true"],
  .lumi-btn[aria-checked="true"],
  .lumi-chip.is-active,
  .lumi-chip[aria-pressed="true"],
  .lumi-segmented-btn.is-active,
  .lumi-segmented-btn[aria-selected="true"] {{
    background: Highlight;
    color: HighlightText;
    border-color: Highlight;
  }}
}}"""

_THEME_INIT_JS = """\
(function () {
  var root = document.documentElement;
  var embedded = false;
  try { embedded = window.self !== window.top; } catch (_) { embedded = true; }
  root.classList.toggle('is-embedded', embedded);

  function syncBody() {
    if (!document.body) return;
    var dt = root.getAttribute('data-theme');
    if (dt === 'dark' || dt === 'light') {
      document.body.classList.toggle('dark-mode', dt === 'dark');
    }
  }
  function applyTheme(theme) {
    if (theme !== 'dark' && theme !== 'light') return;
    root.setAttribute('data-theme', theme);
    syncBody();
  }
  if (typeof MutationObserver === 'function') {
    new MutationObserver(syncBody).observe(root, {
      attributes: true,
      attributeFilter: ['data-theme']
    });
  }
  document.addEventListener('DOMContentLoaded', syncBody);
  try {
    var mq = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)');
    if (mq) {
      if (!root.getAttribute('data-theme')) {
        applyTheme(mq.matches ? 'dark' : 'light');
      } else {
        syncBody();
      }
      if (mq.addEventListener) {
        mq.addEventListener('change', function (e) {
          applyTheme(e.matches ? 'dark' : 'light');
        });
      }
    }
  } catch (_) {}

  window.addEventListener('message', function (e) {
    var d = e.data;
    if (d && (d.type === 'APPLY_THEME' || d.type === 'set-theme') && d.theme) {
      applyTheme(d.theme);
    }
  });

  if (embedded) {
    var lastH = 0;
    function postHeight() {
      var h = Math.ceil(Math.max(root.getBoundingClientRect().bottom, root.scrollHeight));
      if (h > 0 && h !== lastH) {
        lastH = h;
        try { window.parent.postMessage({ type: 'widget-resize', height: h }, '*'); } catch (_) {}
      }
    }
    if (typeof ResizeObserver === 'function') {
      new ResizeObserver(postHeight).observe(root);
    }
    window.addEventListener('load', function () { setTimeout(postHeight, 120); });
  }
})();"""

_PAGE_VAULT_JS = """\
(function () {
  var MAX_BYTES = 65536;
  var nodeId = document.documentElement.getAttribute('data-boom-node-id') || 'default';
  var prefix = 'boom:viz:' + nodeId + ':';
  var embedded = false;
  try { embedded = window.self !== window.top; } catch (_) { embedded = true; }
  var store = Object.create(null);
  var listeners = [];
  var trustedInput = false;
  var inputEvents = [
    'pointerdown', 'mousedown', 'touchstart', 'keydown',
    'input', 'change', 'click', 'paste', 'cut', 'drop', 'wheel'
  ];

  function markTrusted(ev) {
    if (ev && ev.isTrusted) trustedInput = true;
  }
  for (var i = 0; i < inputEvents.length; i++) {
    window.addEventListener(inputEvents[i], markTrusted, true);
  }

  function cloneValue(val) {
    return val === undefined ? undefined : JSON.parse(JSON.stringify(val));
  }
  function byteLength(str) {
    if (typeof TextEncoder === 'function') return new TextEncoder().encode(str).length;
    return unescape(encodeURIComponent(str)).length;
  }
  function assertKey(key) {
    if (typeof key !== 'string' || !key.trim()) {
      var err = new Error('INVALID_KEY');
      err.code = 'INVALID_KEY';
      throw err;
    }
  }
  function notifyRestore(snapshot) {
    for (var j = 0; j < listeners.length; j++) {
      try { listeners[j](cloneValue(snapshot)); } catch (_) {}
    }
  }

  if (!embedded) {
    try {
      for (var k = 0; k < window.localStorage.length; k++) {
        var fullKey = window.localStorage.key(k);
        if (fullKey && fullKey.indexOf(prefix) === 0) {
          var raw = window.localStorage.getItem(fullKey);
          if (raw !== null) store[fullKey.slice(prefix.length)] = JSON.parse(raw);
        }
      }
    } catch (_) {}
  }

  window.addEventListener('message', function (e) {
    var d = e.data;
    if (!d || (d.type !== 'RESTORE_STATE' && d.type !== 'SUPPLEMENTAL_DATA_UPDATE')) return;
    var payload = d.state || d.data || d.payload;
    if (payload && typeof payload === 'object') {
      var ks = Object.keys(payload);
      for (var m = 0; m < ks.length; m++) {
        store[ks[m]] = cloneValue(payload[ks[m]]);
      }
      notifyRestore(store);
    }
  });

  function persistKey(key, serialized) {
    if (!trustedInput) return;
    if (!embedded) {
      try { window.localStorage.setItem(prefix + key, serialized); } catch (_) {}
      return;
    }
    try {
      window.parent.postMessage(
        { type: 'WIDGET_STATE_UPDATE', nodeId: nodeId, key: key, state: cloneValue(store) },
        '*'
      );
    } catch (_) {}
  }

  var vault = Object.freeze({
    MAX_BYTES: MAX_BYTES,
    ready: Promise.resolve(),
    load: function (key) {
      assertKey(key);
      return Object.prototype.hasOwnProperty.call(store, key) ? cloneValue(store[key]) : undefined;
    },
    save: function (key, value) {
      assertKey(key);
      var serialized;
      try {
        serialized = JSON.stringify(value);
      } catch (_) {
        var sErr = new Error('NOT_SERIALIZABLE');
        sErr.code = 'NOT_SERIALIZABLE';
        throw sErr;
      }
      if (serialized === undefined) {
        var uErr = new Error('NOT_SERIALIZABLE');
        uErr.code = 'NOT_SERIALIZABLE';
        throw uErr;
      }
      if (byteLength(serialized) > MAX_BYTES) {
        var lErr = new Error('TOO_LARGE');
        lErr.code = 'TOO_LARGE';
        throw lErr;
      }
      store[key] = JSON.parse(serialized);
      persistKey(key, serialized);
    },
    remove: function (key) {
      assertKey(key);
      delete store[key];
      if (!trustedInput) return;
      if (!embedded) {
        try { window.localStorage.removeItem(prefix + key); } catch (_) {}
      } else {
        try {
          window.parent.postMessage(
            { type: 'WIDGET_STATE_UPDATE', nodeId: nodeId, key: key, state: cloneValue(store) },
            '*'
          );
        } catch (_) {}
      }
    },
    keys: function () {
      return Object.keys(store);
    },
    onRestore: function (cb) {
      if (typeof cb !== 'function') return function () {};
      listeners.push(cb);
      return function () {
        var idx = listeners.indexOf(cb);
        if (idx !== -1) listeners.splice(idx, 1);
      };
    }
  });

  Object.defineProperty(window, 'pageVault', {
    value: vault,
    writable: false,
    configurable: false
  });
})();"""

_A11Y_HELPER_JS = """\
(function () {
  function ensureLiveRegion() {
    if (!document.body || document.getElementById('lumi-chart-live')) return;
    var el = document.createElement('div');
    el.id = 'lumi-chart-live';
    el.className = 'boom-sr-only';
    el.setAttribute('role', 'status');
    el.setAttribute('aria-live', 'polite');
    document.body.appendChild(el);
  }
  function handleGroupKeydown(e) {
    if (e.defaultPrevented) return;
    var key = e.key;
    if (
      key !== 'ArrowRight' && key !== 'ArrowLeft' &&
      key !== 'ArrowDown' && key !== 'ArrowUp' &&
      key !== 'Home' && key !== 'End'
    ) return;
    var target = e.target;
    if (!target || typeof target.closest !== 'function') return;
    var group = target.closest('[role="radiogroup"], [role="tablist"]');
    if (!group) return;
    var itemRole = group.getAttribute('role') === 'tablist' ? '[role="tab"]' : '[role="radio"]';
    var items = Array.prototype.slice.call(group.querySelectorAll(itemRole));
    var idx = items.indexOf(target);
    if (idx === -1 || items.length < 2) return;
    var nextIdx = idx;
    if (key === 'ArrowRight' || key === 'ArrowDown') {
      nextIdx = (idx + 1) % items.length;
    } else if (key === 'ArrowLeft' || key === 'ArrowUp') {
      nextIdx = (idx - 1 + items.length) % items.length;
    } else if (key === 'Home') {
      nextIdx = 0;
    } else if (key === 'End') {
      nextIdx = items.length - 1;
    }
    e.preventDefault();
    for (var i = 0; i < items.length; i++) {
      items[i].setAttribute('tabindex', i === nextIdx ? '0' : '-1');
    }
    items[nextIdx].focus();
    items[nextIdx].click();
  }
  document.addEventListener('DOMContentLoaded', ensureLiveRegion);
  document.addEventListener('keydown', handleGroupKeydown);
})();"""

_SLIDER_NORMALIZER_JS = """\
(function () {
  function syncSlider(el) {
    var min = parseFloat(el.min || '0');
    var max = parseFloat(el.max || '100');
    var val = parseFloat(el.value || '0');
    var ratio = max > min ? Math.max(0, Math.min(1, (val - min) / (max - min))) : 0;
    el.style.setProperty('--progress-ratio', String(ratio));
    el.style.setProperty('--progress', (ratio * 100).toFixed(2) + '%');
  }
  function initSliders() {
    var sliders = document.querySelectorAll('input[type="range"]');
    for (var i = 0; i < sliders.length; i++) syncSlider(sliders[i]);
  }
  document.addEventListener('DOMContentLoaded', initSliders);
  document.addEventListener('input', function (e) {
    if (e.target && e.target.matches && e.target.matches('input[type="range"]')) {
      syncSlider(e.target);
    }
  });
})();"""


def build_csp_content(*, offline_html: bool = False) -> str:
    """Return the strict Content-Security-Policy directive string for `<head>`."""
    return _CSP_OFFLINE if offline_html else _CSP_ONLINE


def build_portable_css(*, offline_html: bool = False) -> str:
    """Return the Portable Luminous CSS token + `.lumi-*` component sheet."""
    if offline_html:
        font_import = ""
        ff_sans = "system-ui, 'Inter', 'Noto Sans', sans-serif"
        ff_mono = "'JetBrains Mono', 'Noto Sans Mono', monospace"
    else:
        font_import = _GOOGLE_FONTS_IMPORT
        ff_sans = (
            "'Google Sans Flex', 'Google Sans Text', 'Google Sans', "
            "system-ui, 'Inter', 'Noto Sans', sans-serif"
        )
        ff_mono = (
            "'Google Sans Code', 'Google Sans Mono', "
            "'JetBrains Mono', 'Noto Sans Mono', monospace"
        )
    return _PORTABLE_CSS_TEMPLATE.format(
        font_import=font_import,
        ff_sans=ff_sans,
        ff_mono=ff_mono,
        dark_tokens=_DARK_TOKENS_BLOCK,
    )


def build_theme_init_js() -> str:
    """Return `boom-theme-init` JS (theme sync, `is-embedded`, and `widget-resize`)."""
    return _THEME_INIT_JS


def build_page_vault_js() -> str:
    """Return the `boom-page-vault` script exposing frozen `window.pageVault`."""
    return _PAGE_VAULT_JS


def build_a11y_helper_js() -> str:
    """Return the `boom-a11y-helper` script (`#lumi-chart-live` + roving tabindex fallback)."""
    return _A11Y_HELPER_JS


def build_slider_normalizer_js() -> str:
    """Return the conditional range-slider progress normalizer script."""
    return _SLIDER_NORMALIZER_JS


def render_portable_head_runtime(*, offline_html: bool = False) -> str:
    """Render `<style id="boom-lumi-tokens">` plus head init/vault runtime `<script>` tags."""
    css = build_portable_css(offline_html=offline_html)
    return (
        f'<style id="boom-lumi-tokens">\n{css}\n</style>\n'
        f'<script id="boom-theme-init">\n{_THEME_INIT_JS}\n</script>\n'
        f'<script id="boom-page-vault">\n{_PAGE_VAULT_JS}\n</script>'
    )


def render_portable_body_runtime(*, include_slider_normalizer: bool = False) -> str:
    """Render trailing body runtime scripts (`boom-a11y-helper` + optional slider normalizer)."""
    parts = [f'<script id="boom-a11y-helper">\n{_A11Y_HELPER_JS}\n</script>']
    if include_slider_normalizer:
        parts.append(f'<script id="boom-slider-normalizer">\n{_SLIDER_NORMALIZER_JS}\n</script>')
    return "\n".join(parts)


__all__ = [
    "LUMI_CLASS_NAMES",
    "LUMI_TOKEN_NAMES",
    "build_a11y_helper_js",
    "build_csp_content",
    "build_page_vault_js",
    "build_portable_css",
    "build_slider_normalizer_js",
    "build_theme_init_js",
    "render_portable_body_runtime",
    "render_portable_head_runtime",
]

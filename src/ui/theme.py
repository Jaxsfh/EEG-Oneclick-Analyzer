"""暮蓝雪山主题：背景资产、色板与 Streamlit 全局样式（FR-06 / 05-ui-report §1.8）。"""

from __future__ import annotations

import base64
from pathlib import Path

UI_DIR = Path(__file__).resolve().parent
BACKGROUND_PATH = UI_DIR / "assets" / "twilight_mountains.jpg"
BACKGROUND_SOURCE_PATH = UI_DIR / "assets" / "twilight_mountains_source.jpg"


def background_data_uri(path: str | Path = BACKGROUND_PATH) -> str | None:
    """读取本地背景并转 Data URI；资产缺失返回 None，由主题渐变兜底。"""
    file_path = Path(path)
    if not file_path.is_file():
        return None
    encoded = base64.b64encode(file_path.read_bytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}"


_THEME_CSS = """
:root {
  --eeg-bg: #0b1224;
  --eeg-bg-soft: #121d38;
  --card-bg-alpha: __CARD_ALPHA__;
  --bg-scrim-alpha: __SCRIM_ALPHA__;
  --eeg-surface: rgba(17, 25, 48, var(--card-bg-alpha));
  --eeg-surface-strong: rgba(11, 18, 36, 0.9);
  --eeg-surface-soft: rgba(28, 43, 78, 0.52);
  --eeg-border: rgba(180, 205, 255, 0.16);
  --eeg-border-strong: rgba(196, 214, 255, 0.3);
  --eeg-text: #f1f5f9;
  --eeg-muted: #cbd5e1;
  --eeg-subtle: #94a3b8;
  --eeg-accent: #f5a642;
  --eeg-accent-strong: #e8922d;
  --eeg-accent-soft: rgba(245, 166, 66, 0.14);
  --eeg-green: #86efac;
  --eeg-yellow: #fde68a;
  --eeg-red: #fca5a5;
  --eeg-info: #93c5fd;
  --eeg-unavailable: #cbd5e1;
  --eeg-radius: 16px;
  --eeg-blur: 14px;
  --eeg-scrim:
    radial-gradient(ellipse at 50% 8%, rgba(77, 111, 196, calc(var(--bg-scrim-alpha) * 1.1)), transparent 52%),
    linear-gradient(180deg, rgba(5, 10, 22, var(--bg-scrim-alpha)) 0%, rgba(7, 13, 28, var(--bg-scrim-alpha)) 56%, rgba(4, 9, 20, var(--bg-scrim-alpha)) 100%);
  --eeg-font: "Segoe UI", "Microsoft YaHei", "Noto Sans CJK SC", "PingFang SC", sans-serif;
}

html, body, .stApp, [data-testid="stAppViewContainer"] {
  color: var(--eeg-text);
  font-family: var(--eeg-font);
}

.stApp {
  background-color: var(--eeg-bg);
  background-image: var(--eeg-scrim), __EEG_BACKGROUND__;
  background-size: cover, cover;
  background-position: center, center bottom;
  background-repeat: no-repeat, no-repeat;
  background-attachment: fixed, fixed;
}

[data-testid="stAppViewContainer"],
[data-testid="stMain"],
[data-testid="stMainBlockContainer"],
[data-testid="stHeader"] {
  background: transparent !important;
}

[data-testid="stDecoration"] {
  height: 2px;
  background: linear-gradient(90deg, transparent, var(--eeg-accent), transparent);
}

[data-testid="stMainBlockContainer"], .block-container {
  max-width: 1320px;
  padding-top: 1.4rem;
  padding-bottom: 18vh;
  padding-left: clamp(1rem, 2vw, 2.5rem);
  padding-right: clamp(1rem, 2vw, 2.5rem);
}

[data-testid="stSidebar"] {
  background: linear-gradient(180deg, rgba(8, 14, 30, 0.9), rgba(12, 20, 40, 0.72)) !important;
  border-right: 1px solid var(--eeg-border);
  backdrop-filter: blur(18px);
  -webkit-backdrop-filter: blur(18px);
}

[data-testid="stSidebar"] > div:first-child {
  background: transparent !important;
}

[data-testid="stSidebar"] .stMarkdown p,
[data-testid="stSidebar"] .stCaption {
  color: var(--eeg-muted);
}

h1, h2, h3, h4, .stMarkdown h1, .stMarkdown h2, .stMarkdown h3 {
  color: var(--eeg-text);
  letter-spacing: -0.015em;
}

h1 {
  text-shadow: 0 2px 22px rgba(124, 158, 235, 0.26), 0 1px 3px rgba(0,0,0,.35);
}

.stMarkdown p, .eeg-hero-sub, .eeg-brand p, .eeg-side-card, [data-testid="stCaption"] {
  text-shadow: 0 1px 2px rgba(0, 0, 0, .32);
}

p, li, label, .stMarkdown, .stCaption {
  color: var(--eeg-muted);
}

a {
  color: var(--eeg-accent);
}

::selection {
  background: rgba(245, 166, 66, 0.36);
  color: #fff;
}

.eeg-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 0.55rem;
  color: var(--eeg-accent);
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.16em;
  text-transform: uppercase;
  margin-bottom: 0.15rem;
}

.eeg-eyebrow::before {
  content: "";
  width: 26px;
  height: 1px;
  background: var(--eeg-accent);
  box-shadow: 0 0 12px rgba(245, 166, 66, 0.8);
}

.eeg-hero-sub {
  max-width: 74ch;
  color: var(--eeg-muted);
  font-size: 0.96rem;
  line-height: 1.7;
  margin: 0.1rem 0 0.8rem;
}

.eeg-version-chip {
  display: inline-flex;
  align-items: center;
  gap: 0.35rem;
  padding: 0.22rem 0.6rem;
  border: 1px solid rgba(245, 166, 66, 0.36);
  border-radius: 999px;
  background: var(--eeg-accent-soft);
  color: #ffd9a0;
  font-size: 0.75rem;
  font-weight: 600;
}

.eeg-brand {
  padding: 0.2rem 0 1.1rem;
  border-bottom: 1px solid var(--eeg-border);
  margin-bottom: 1rem;
}

.eeg-brand-mark {
  width: 38px;
  height: 38px;
  display: grid;
  place-items: center;
  border-radius: 12px;
  background: linear-gradient(145deg, #2d4987, #131f3d 68%);
  border: 1px solid rgba(192, 212, 255, 0.3);
  box-shadow: 0 8px 24px rgba(2, 8, 22, 0.35), inset 0 1px rgba(255, 255, 255, 0.16);
  color: #ffd9a0;
  font-weight: 800;
  letter-spacing: 0.04em;
  margin-bottom: 0.7rem;
}

.eeg-brand h2 {
  margin: 0;
  font-size: 1.05rem;
  color: var(--eeg-text);
}

.eeg-brand p {
  margin: 0.3rem 0 0;
  color: var(--eeg-subtle);
  font-size: 0.78rem;
  line-height: 1.6;
}

.eeg-side-card {
  padding: 0.8rem 0.85rem;
  margin: 0.75rem 0;
  border: 1px solid var(--eeg-border);
  border-radius: 13px;
  background: rgba(10, 17, 35, 0.52);
  color: var(--eeg-muted);
  font-size: 0.78rem;
  line-height: 1.65;
}

.eeg-side-card strong {
  color: var(--eeg-text);
}

.eeg-side-card .accent {
  color: var(--eeg-accent);
}

[data-testid="stFileUploaderDropzone"] {
  min-height: 76px;
  background: rgba(9, 16, 33, 0.56) !important;
  border: 1px dashed rgba(245, 166, 66, 0.44) !important;
  border-radius: 14px !important;
  transition: border-color 160ms ease, background 160ms ease, box-shadow 160ms ease;
}

[data-testid="stFileUploaderDropzone"]:hover {
  border-color: rgba(245, 166, 66, 0.85) !important;
  background: rgba(19, 31, 58, 0.7) !important;
  box-shadow: 0 0 0 3px rgba(245, 166, 66, 0.08);
}

[data-testid="stFileUploaderDropzone"] button,
[data-testid="stFileUploaderDropzone"] [kind="secondary"] {
  background: rgba(28, 43, 78, 0.62) !important;
  border: 1px solid var(--eeg-border-strong) !important;
  color: var(--eeg-text) !important;
  border-radius: 10px !important;
}

div[data-testid="stVerticalBlockBorderWrapper"],
div.st-key-upload_panel {
  background: var(--eeg-surface);
  border: 1px solid var(--eeg-border) !important;
  border-radius: 20px !important;
  box-shadow: 0 22px 56px rgba(2, 6, 20, 0.26), inset 0 1px rgba(255, 255, 255, 0.05);
  backdrop-filter: blur(var(--eeg-blur));
  -webkit-backdrop-filter: blur(var(--eeg-blur));
  padding: 0.55rem 1rem 0.8rem;
}

div.st-key-upload_panel {
  max-width: 1040px;
  margin-left: auto;
  margin-right: auto;
}

.stButton button,
[data-testid="stDownloadButton"] button {
  min-height: 2.65rem;
  border-radius: 12px;
  border: 1px solid var(--eeg-border-strong);
  background: rgba(24, 38, 70, 0.58);
  color: var(--eeg-text);
  font-weight: 650;
  backdrop-filter: blur(8px);
  transition: transform 150ms ease, border-color 150ms ease, background 150ms ease, box-shadow 150ms ease;
}

.stButton button:hover,
[data-testid="stDownloadButton"] button:hover {
  border-color: rgba(245, 166, 66, 0.72);
  background: rgba(35, 52, 88, 0.78);
  transform: translateY(-1px);
}

.stButton button[kind="primary"],
button[kind="primary"],
[data-testid="stBaseButton-primary"] {
  background: linear-gradient(135deg, var(--eeg-accent), var(--eeg-accent-strong));
  border-color: rgba(255, 214, 160, 0.6);
  box-shadow: 0 9px 24px rgba(232, 146, 45, 0.24);
}

.stButton button[kind="primary"],
.stButton button[kind="primary"] *,
button[kind="primary"],
button[kind="primary"] *,
[data-testid="stBaseButton-primary"],
[data-testid="stBaseButton-primary"] * {
  color: #1a1308 !important;
  fill: #1a1308 !important;
}

[data-testid="stAlert"] {
  background: rgba(14, 24, 46, 0.75) !important;
  border-color: var(--eeg-border) !important;
  backdrop-filter: blur(10px);
}

.stButton button[kind="primary"]:hover,
button[kind="primary"]:hover,
[data-testid="stBaseButton-primary"]:hover {
  background: linear-gradient(135deg, #ffc065, var(--eeg-accent));
  box-shadow: 0 12px 30px rgba(232, 146, 45, 0.34);
}

button:focus-visible,
input:focus-visible,
textarea:focus-visible,
[role="tab"]:focus-visible,
[data-baseweb="select"]:focus-within {
  outline: 2px solid var(--eeg-accent) !important;
  outline-offset: 2px;
}

[data-testid="stDataFrame"] {
  border: 1px solid var(--eeg-border) !important;
  border-radius: 14px !important;
  overflow: hidden;
  box-shadow: inset 0 1px rgba(255, 255, 255, 0.04);
}

[data-testid="stDataFrame"] > div {
  background: rgba(10, 17, 35, 0.42);
}

[data-testid="stExpander"] {
  border: 1px solid var(--eeg-border) !important;
  border-radius: 14px !important;
  overflow: hidden;
  background: rgba(11, 18, 36, 0.48);
}

[data-testid="stExpander"] summary {
  color: var(--eeg-text);
}

[data-testid="stExpander"] summary:hover {
  color: var(--eeg-accent);
}

[data-testid="stTabs"] {
  background: var(--eeg-surface);
  border: 1px solid var(--eeg-border);
  border-radius: 20px;
  padding: 0.75rem 1rem 1.15rem;
  box-shadow: 0 22px 56px rgba(2, 6, 20, 0.26), inset 0 1px rgba(255, 255, 255, 0.05);
  backdrop-filter: blur(var(--eeg-blur));
  -webkit-backdrop-filter: blur(var(--eeg-blur));
}

div[data-baseweb="tab-list"],
div[role="tablist"] {
  gap: 0.2rem;
  padding: 0.25rem;
  border: 1px solid var(--eeg-border);
  border-radius: 13px;
  background: rgba(8, 14, 30, 0.52);
}

button[data-baseweb="tab"],
div[data-testid="stTab"][role="tab"] {
  border-radius: 9px;
  color: var(--eeg-subtle);
  font-weight: 600;
  padding: 0.55rem 0.8rem;
}

button[data-baseweb="tab"]:hover,
div[data-testid="stTab"][role="tab"]:hover {
  color: var(--eeg-text);
  background: rgba(255, 255, 255, 0.04);
}

button[data-baseweb="tab"][aria-selected="true"],
div[data-testid="stTab"][aria-selected="true"] {
  color: #ffd9a0;
  background: rgba(245, 166, 66, 0.14);
}

div[data-baseweb="tab-highlight"] {
  background-color: var(--eeg-accent) !important;
  height: 3px;
}

div[data-baseweb="tab-border"] {
  background-color: var(--eeg-border) !important;
}

div[data-baseweb="tab-panel"],
div[role="tabpanel"] {
  padding-top: 1rem;
}

[data-testid="stImage"] {
  background: linear-gradient(145deg, #f8fafc, #eef3fb);
  padding: 0.7rem;
  border: 1px solid rgba(255, 255, 255, 0.62);
  border-radius: 16px;
  box-shadow: 0 16px 36px rgba(1, 5, 16, 0.3), inset 0 1px rgba(255, 255, 255, 0.8);
}

[data-testid="stImage"] img {
  border-radius: 10px;
  cursor: zoom-in;
}

[data-testid="stImage"] button,
[data-testid="stImage"] [data-testid="stElementToolbar"],
[data-testid="stImage"] [data-testid="stImageButton"] {
  display: none !important;
}

[data-testid="stImage"] figcaption,
[data-testid="stImage"] p,
[data-testid="stImage"] span,
[data-testid="stImageCaption"],
figure figcaption {
  color: #334155 !important;
}

[data-testid="stMetric"] {
  padding: 0.75rem 0.95rem;
  border: 1px solid var(--eeg-border);
  border-radius: 15px;
  background: rgba(17, 28, 53, 0.64);
  box-shadow: inset 0 1px rgba(255, 255, 255, 0.05);
  backdrop-filter: blur(10px);
}

[data-testid="stMetricValue"] {
  color: var(--eeg-text);
  font-variant-numeric: tabular-nums;
}

[data-testid="stMetricLabel"] {
  color: var(--eeg-subtle);
}

[data-testid="stProgress"] > div > div > div {
  background: linear-gradient(90deg, var(--eeg-accent-strong), #ffd18a);
}

[data-testid="stAlert"] {
  border: 1px solid var(--eeg-border);
  border-radius: 13px;
  backdrop-filter: blur(10px);
}

.eeg-quality-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 0.48rem;
  margin: 0.45rem 0 1rem;
}

.eeg-quality-badge {
  display: inline-flex;
  align-items: center;
  gap: 0.38rem;
  padding: 0.3rem 0.58rem;
  border-radius: 999px;
  border: 1px solid transparent;
  font-size: 0.76rem;
  font-weight: 700;
  line-height: 1.2;
  letter-spacing: 0.01em;
  white-space: nowrap;
}

.eeg-quality-badge .q-id {
  font-variant-numeric: tabular-nums;
}

.eeg-quality-badge.green { color: #052e16; background: var(--eeg-green); border-color: #4ade80; }
.eeg-quality-badge.yellow { color: #422006; background: var(--eeg-yellow); border-color: #facc15; }
.eeg-quality-badge.red { color: #450a0a; background: var(--eeg-red); border-color: #f87171; }
.eeg-quality-badge.info { color: #082f49; background: var(--eeg-info); border-color: #60a5fa; }
.eeg-quality-badge.unavailable { color: #1e293b; background: var(--eeg-unavailable); border-color: #94a3b8; }

.eeg-quality-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 0.9rem;
  margin: 0 0 0.9rem;
  color: var(--eeg-subtle);
  font-size: 0.75rem;
}

.eeg-quality-legend span::before {
  content: "";
  display: inline-block;
  width: 7px;
  height: 7px;
  border-radius: 50%;
  margin-right: 0.35rem;
  vertical-align: 0.05em;
  background: currentColor;
}

.eeg-quality-legend .green { color: var(--eeg-green); }
.eeg-quality-legend .yellow { color: var(--eeg-yellow); }
.eeg-quality-legend .red { color: var(--eeg-red); }
.eeg-quality-legend .info { color: var(--eeg-info); }
.eeg-quality-legend .unavailable { color: var(--eeg-unavailable); }

.eeg-interpret-card {
  margin: 0.45rem 0;
  padding: 0.65rem 0.9rem;
  border-left: 4px solid var(--eeg-info);
  border-radius: 0 12px 12px 0;
  background: rgba(14, 24, 46, 0.58);
}

.eeg-interpret-card.refusal {
  border-left-color: var(--eeg-accent);
  background: rgba(245, 166, 66, 0.08);
}

.eeg-interpret-card.limitation {
  border-left-color: var(--eeg-subtle);
  background: rgba(148, 163, 184, 0.07);
}

.eeg-interpret-card .rule {
  color: var(--eeg-accent);
  font-size: 0.72rem;
  font-weight: 800;
  letter-spacing: 0.04em;
}

.eeg-interpret-card .copy {
  color: var(--eeg-text);
  margin-top: 0.18rem;
  line-height: 1.6;
}

.eeg-interpret-card .evidence {
  color: var(--eeg-subtle);
  font-size: 0.74rem;
  margin-top: 0.24rem;
  font-variant-numeric: tabular-nums;
}

.eeg-export-note {
  min-height: 3rem;
  color: var(--eeg-subtle);
  font-size: 0.78rem;
  line-height: 1.55;
  margin-bottom: 0.35rem;
}

.eeg-section-caption {
  color: var(--eeg-subtle) !important;
  font-size: 0.78rem;
}

@media (max-width: 900px) {
  .stApp {
    background-attachment: scroll, scroll;
    background-position: center, center bottom;
  }
  [data-testid="stMainBlockContainer"], .block-container {
    padding-left: 0.8rem;
    padding-right: 0.8rem;
  }
}

@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
"""

_FALLBACK_BACKGROUND = (
    "radial-gradient(ellipse at 18% 10%, rgba(64, 92, 164, 0.42), transparent 55%),"
    "radial-gradient(ellipse at 82% 22%, rgba(232, 146, 45, 0.12), transparent 42%),"
    "linear-gradient(155deg, #142348 0%, #0b1328 52%, #070c19 100%)"
)


def build_theme_css(
    background_uri: str | None,
    card_alpha: float = 0.62,
    scrim_alpha: float = 0.18,
) -> str:
    photo = f'url("{background_uri}")' if background_uri else _FALLBACK_BACKGROUND
    return (
        _THEME_CSS
        .replace("__EEG_BACKGROUND__", photo)
        .replace("__CARD_ALPHA__", f"{float(card_alpha):.2f}")
        .replace("__SCRIM_ALPHA__", f"{float(scrim_alpha):.2f}")
    )
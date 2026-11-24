"""theme.py -- FIU visual identity: colours, CSS, logo and chart styling.

Everything that decides how the app *looks* lives here so a brand change is
a one-file edit:

* ``PALETTE``            -- the official FIU colours and neutrals.
* ``get_css()``          -- the full stylesheet (light "Crisp White" and dark
                            "Navy" modes), served at ``/theme.css``.
* ``logo_html()``        -- logo loader: uses an official asset dropped into
                            ``static/brand/`` if present, otherwise renders
                            the built-in SVG fallback.
* ``plotly_layout()``    -- chart styling that follows the active theme.

Brand rule enforced here: no red / purple / green / orange anywhere in the
UI chrome.  Alerts use FIU Magenta, "good" states use FIU Gold or Navy.
"""
import os
from markupsafe import Markup

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
BRAND_DIR = os.path.join(BASE_DIR, "static", "brand")

PALETTE = {
    "blue": "#081E3F",        # FIU Blue: nav, sidebar, headers
    "gold": "#B6862C",        # FIU Gold: primary actions, active tabs, borders
    "gold_light": "#D1A644",
    "bright": "#FFCC00",      # hover, highlights, KPI call-outs, WIP-at-limit
    "cyan": "#00B7D5",        # secondary data series, "In Progress" tags
    "magenta": "#CC0066",     # blocked / overdue / WIP breach / critical
    "white": "#FFFFFF",
    "canvas": "#F4F4F4",
    "gray": "#E6E6E6",
    "text": "#333333",
}

# The series colours used by every chart, in order.
CHART_COLORWAY = ["#081E3F", "#B6862C", "#00B7D5", "#CC0066", "#FFCC00",
                  "#4A6FA5", "#D1A644", "#7FDCEB"]

PRIORITY_COLORS = {"critical": "#CC0066", "high": "#B6862C",
                   "medium": "#00B7D5", "low": "#9AA4B5"}
TYPE_COLORS = {"feature": "#081E3F", "bug": "#CC0066",
               "tech_debt": "#B6862C", "research": "#00B7D5"}


# --------------------------------------------------------------------------
# Logo
# --------------------------------------------------------------------------
def _block_logo_svg(variant="knockout"):
    """Built-in fallback for the FIU Block Logo: three blocky letters over a
    gold rule.  ``knockout`` (white strokes) is for dark FIU Blue backgrounds,
    ``positive`` (navy strokes) for white backgrounds.

    This is a *stand-in*.  Drop the official artwork into static/brand/ as
    fiu-block-knockout.svg|png and fiu-block-positive.svg|png and the loader
    below will use it automatically.
    """
    ink = "#FFFFFF" if variant == "knockout" else "#081E3F"
    gold = "#D1A644" if variant == "knockout" else "#B6862C"
    return (
        '<svg class="fiu-logo-svg" viewBox="0 0 150 56" role="img" '
        'aria-label="FIU" xmlns="http://www.w3.org/2000/svg">'
        f'<g fill="{ink}">'
        # F
        '<path d="M4 4h30v10H15v8h17v10H15v16H4z"/>'
        # I
        '<path d="M44 4h30v10H64v24h10v10H44V38h10V14H44z"/>'
        # U
        '<path d="M84 4h11v30h18V4h11v34q0 10-10 10H94q-10 0-10-10z"/>'
        '</g>'
        f'<rect x="4" y="52" width="128" height="3" fill="{gold}"/>'
        '</svg>'
    )


def _panther_mark_svg(variant="knockout"):
    """Simplified panther-head mark (fallback for the FIU Panther Head)."""
    ink = "#FFFFFF" if variant == "knockout" else "#081E3F"
    gold = "#D1A644" if variant == "knockout" else "#B6862C"
    return (
        '<svg class="fiu-logo-svg" viewBox="0 0 64 64" role="img" '
        'aria-label="FIU Panther" xmlns="http://www.w3.org/2000/svg">'
        f'<path fill="{ink}" d="M8 6l14 10c3-1 7-2 10-2s7 1 10 2L56 6l-3 20 '
        'c4 6 3 14-3 20l-10 10H20L10 46C4 40 3 32 7 26z"/>'
        f'<path fill="{gold}" d="M20 30l8 4-8 4zM44 30l-8 4 8 4zM32 40l5 6h-10z"/>'
        '</svg>'
    )


def logo_html(variant="knockout", kind="block", height=40):
    """Return markup for the FIU logo.

    Looks for an official asset first (``static/brand/fiu-<kind>-<variant>.svg``
    then ``.png``).  If none exists, renders the built-in SVG.  The <img> also
    carries an ``onerror`` hook that swaps in the fallback if the file is
    present but fails to load.  Clear-space padding is applied by the
    ``.fiu-logo`` CSS class (padding = 1/4 of the logo height).
    """
    kind = "panther" if kind == "panther" else "block"
    fallback = (_panther_mark_svg if kind == "panther" else _block_logo_svg)(variant)
    for ext in ("svg", "png"):
        fname = f"fiu-{kind}-{variant}.{ext}"
        if os.path.exists(os.path.join(BRAND_DIR, fname)):
            # If the official file fails to load, hide it and reveal the built-in SVG.
            return Markup(
                f'<span class="fiu-logo" style="--logo-h:{height}px">'
                f'<img src="/static/brand/{fname}" alt="FIU" height="{height}" '
                "onerror=\"this.style.display='none';this.nextElementSibling.hidden=false\">"
                f'<span hidden>{fallback}</span></span>'
            )
    return Markup(f'<span class="fiu-logo" style="--logo-h:{height}px">{fallback}</span>')


# --------------------------------------------------------------------------
# Plotly
# --------------------------------------------------------------------------
def plotly_layout(theme="light"):
    dark = theme == "dark"
    text = "#E9EEF6" if dark else "#333333"
    grid = "rgba(255,255,255,0.10)" if dark else "rgba(8,30,63,0.09)"
    return {
        "paper_bgcolor": "rgba(0,0,0,0)",
        "plot_bgcolor": "rgba(0,0,0,0)",
        "font": {"family": "Inter, 'Segoe UI', system-ui, sans-serif",
                 "color": text, "size": 12},
        "colorway": CHART_COLORWAY if not dark else
        ["#FFCC00", "#00B7D5", "#D1A644", "#CC0066", "#FFFFFF",
         "#7FDCEB", "#B6862C", "#4A6FA5"],
        "margin": {"l": 52, "r": 20, "t": 44, "b": 44},
        "xaxis": {"gridcolor": grid, "zeroline": False, "linecolor": grid},
        "yaxis": {"gridcolor": grid, "zeroline": False, "linecolor": grid},
        "legend": {"orientation": "h", "y": -0.2, "font": {"size": 11}},
        "hoverlabel": {"font": {"family": "Inter, system-ui, sans-serif"}},
    }


# --------------------------------------------------------------------------
# CSS
# --------------------------------------------------------------------------
def _vars_block():
    p = PALETTE
    return f"""
:root {{
  --blue: {p['blue']}; --gold: {p['gold']}; --gold-light: {p['gold_light']};
  --bright: {p['bright']}; --cyan: {p['cyan']}; --magenta: {p['magenta']};
  --canvas: {p['canvas']}; --surface: {p['white']}; --col-bg: {p['gray']};
  --text: {p['text']}; --muted: #6B7585; --border: #D9DCE2;
  --header-bg: {p['blue']}; --header-text: #FFFFFF;
  --card-shadow: 0 1px 2px rgba(8,30,63,.10), 0 2px 8px rgba(8,30,63,.06);
  --pop-shadow: 0 20px 60px rgba(8,30,63,.35);
  --btn-text: {p['blue']}; --btn-bg: {p['gold']}; --btn-bg-hover: {p['bright']};
  --th-bg: {p['blue']}; --th-text: #FFFFFF;
  --input-bg: #FFFFFF; --chip-bg: #EEF0F4; --link: {p['blue']};
  --accent-text: {p['gold']};
  --radius: 12px;
}}
[data-theme="dark"] {{
  --canvas: #061226; --surface: #0F2748; --col-bg: #0A1B36;
  --text: #E9EEF6; --muted: #98A6BD; --border: rgba(255,255,255,.12);
  --header-bg: #040E1F; --card-shadow: 0 1px 2px rgba(0,0,0,.4), 0 4px 14px rgba(0,0,0,.25);
  --btn-bg: {p['gold_light']}; --th-bg: #0B2A54; --input-bg: #0A1B36;
  --chip-bg: rgba(255,255,255,.08); --link: {p['gold_light']};
  --accent-text: {p['gold_light']};
}}
"""


_CSS = r"""
*{box-sizing:border-box}
html{color-scheme:light}
[data-theme="dark"]{color-scheme:dark}
body{margin:0;background:var(--canvas);color:var(--text);
  font-family:Inter,"Segoe UI",system-ui,-apple-system,Roboto,Helvetica,Arial,sans-serif;
  font-size:14px;line-height:1.45;-webkit-font-smoothing:antialiased}
a{color:var(--link);text-decoration:none} a:hover{text-decoration:underline}
h1,h2,h3,h4{margin:0;color:var(--text);font-weight:700;letter-spacing:-.01em}
h1{font-size:1.55rem} h2{font-size:1.15rem} h3{font-size:1rem}
.muted{color:var(--muted)} .small{font-size:.8rem} .mono{font-variant-numeric:tabular-nums}
.hidden,[hidden]{display:none!important}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.spacer{flex:1}
.grow{flex:1;min-width:0}

/* ---------- logo ---------- */
.fiu-logo{display:inline-flex;align-items:center;padding:calc(var(--logo-h,40px)/4) calc(var(--logo-h,40px)/4) calc(var(--logo-h,40px)/4) 0}
.fiu-logo-svg,.fiu-logo img{height:var(--logo-h,40px);width:auto;display:block}

/* ---------- header ---------- */
.app-header{background:var(--header-bg);color:var(--header-text);position:sticky;top:0;z-index:50;
  border-bottom:3px solid var(--gold);box-shadow:0 2px 14px rgba(8,30,63,.25)}
.app-header-in{display:flex;align-items:center;gap:18px;padding:0 22px;min-height:62px;max-width:1900px;margin:0 auto}
.brand{display:flex;align-items:center;gap:14px;color:#fff;text-decoration:none!important}
.brand-title{display:flex;flex-direction:column;line-height:1.1;padding-left:14px;border-left:1px solid rgba(255,255,255,.25)}
.brand-title b{font-size:1.02rem;letter-spacing:.02em;color:#fff}
.brand-title span{font-size:.68rem;letter-spacing:.14em;text-transform:uppercase;color:var(--gold-light)}
.nav{display:flex;gap:2px;margin-left:10px;align-self:stretch;overflow-x:auto}
.nav a{color:rgba(255,255,255,.82);padding:0 13px;display:flex;align-items:center;font-weight:600;font-size:.86rem;
  border-bottom:3px solid transparent;margin-bottom:-3px;white-space:nowrap;text-decoration:none!important;transition:.15s}
.nav a:hover{color:#fff;background:rgba(255,255,255,.07)}
.nav a.active{color:#fff;border-bottom-color:var(--bright)}
.hdr-right{display:flex;align-items:center;gap:10px}
.icon-btn{background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.16);color:#fff;width:36px;height:36px;
  border-radius:10px;cursor:pointer;display:inline-flex;align-items:center;justify-content:center;font-size:1rem;position:relative;transition:.15s}
.icon-btn:hover{background:var(--bright);color:var(--blue);border-color:var(--bright)}
.icon-btn .dot{position:absolute;top:-5px;right:-5px;background:var(--magenta);color:#fff;font-size:.62rem;font-weight:700;
  min-width:17px;height:17px;border-radius:9px;display:flex;align-items:center;justify-content:center;padding:0 4px}
.user-chip{display:flex;align-items:center;gap:9px;padding:3px 12px 3px 4px;border-radius:22px;background:rgba(255,255,255,.08);
  border:1px solid rgba(255,255,255,.16);color:#fff}
.user-chip .who{display:flex;flex-direction:column;line-height:1.1}
.user-chip .who b{font-size:.8rem} .user-chip .who span{font-size:.64rem;color:var(--gold-light);text-transform:uppercase;letter-spacing:.08em}
.avatar{width:28px;height:28px;border-radius:50%;background:var(--gold-light);color:var(--blue);font-weight:800;font-size:.68rem;
  display:inline-flex;align-items:center;justify-content:center;flex:0 0 auto;border:2px solid var(--surface)}
.avatar.lg{width:38px;height:38px;font-size:.85rem}
.avatar.none{background:var(--chip-bg);color:var(--muted);border:1px dashed var(--muted)}
.notif-pop{position:absolute;right:0;top:44px;width:340px;background:var(--surface);color:var(--text);border-radius:12px;
  box-shadow:var(--pop-shadow);border:1px solid var(--border);z-index:80;overflow:hidden;text-align:left}
.notif-pop h4{padding:12px 14px;background:var(--blue);color:#fff;font-size:.85rem}
.notif-item{padding:10px 14px;border-bottom:1px solid var(--border);font-size:.82rem}
.notif-item.warning{border-left:4px solid var(--bright)} .notif-item.critical{border-left:4px solid var(--magenta)} .notif-item.info{border-left:4px solid var(--cyan)}
.notif-item time{display:block;color:var(--muted);font-size:.7rem;margin-top:2px}

/* ---------- page ---------- */
.page{max-width:1900px;margin:0 auto;padding:20px 22px 60px}
.page-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;flex-wrap:wrap;margin-bottom:16px}
.page-head .sub{color:var(--muted);margin-top:2px}
.eyebrow{font-size:.7rem;font-weight:700;letter-spacing:.14em;text-transform:uppercase;color:var(--accent-text)}
.panel{background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);box-shadow:var(--card-shadow);padding:16px 18px}
.panel.gold-top{border-top:4px solid var(--gold)}
.panel-title{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:10px}
.grid{display:grid;gap:16px}
.g2{grid-template-columns:repeat(2,minmax(0,1fr))} .g3{grid-template-columns:repeat(3,minmax(0,1fr))}
.g4{grid-template-columns:repeat(4,minmax(0,1fr))}
@media(max-width:1100px){.g3,.g4{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:760px){.g2,.g3,.g4{grid-template-columns:1fr}.app-header-in{flex-wrap:wrap;padding:8px 14px}.page{padding:14px 12px 50px}.user-chip .who{display:none}}

/* ---------- buttons & inputs ---------- */
.btn{border:1px solid transparent;border-radius:9px;padding:8px 14px;font:inherit;font-weight:700;font-size:.84rem;cursor:pointer;
  display:inline-flex;align-items:center;gap:7px;transition:.15s;text-decoration:none!important;white-space:nowrap}
.btn-primary{background:var(--btn-bg);color:var(--btn-text)}
.btn-primary:hover{background:var(--btn-bg-hover);box-shadow:0 2px 10px rgba(255,204,0,.45)}
.btn-secondary{background:transparent;color:var(--text);border-color:var(--border)}
.btn-secondary:hover{border-color:var(--gold);color:var(--accent-text);background:rgba(182,134,44,.08)}
.btn-navy{background:var(--blue);color:#fff} [data-theme="dark"] .btn-navy{background:#16407A}
.btn-navy:hover{background:var(--bright);color:var(--blue)}
.btn-danger{background:var(--magenta);color:#fff} .btn-danger:hover{filter:brightness(1.12)}
.btn-ghost{background:transparent;color:var(--muted);padding:6px 9px} .btn-ghost:hover{color:var(--accent-text);background:var(--chip-bg)}
.btn-sm{padding:5px 10px;font-size:.76rem;border-radius:8px}
.btn:disabled{opacity:.5;cursor:not-allowed}
input,select,textarea{font:inherit;color:var(--text);background:var(--input-bg);border:1px solid var(--border);border-radius:9px;padding:8px 10px;width:100%;transition:.15s}
input:focus,select:focus,textarea:focus{outline:none;border-color:var(--gold);box-shadow:0 0 0 3px rgba(182,134,44,.22)}
textarea{resize:vertical;min-height:70px}
input[type=checkbox],input[type=radio]{width:auto;accent-color:var(--gold)}
label.f{display:block;font-size:.72rem;font-weight:700;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin-bottom:4px}
.form-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}
.form-grid .full{grid-column:1/-1}
.switch{display:inline-flex;align-items:center;gap:8px;cursor:pointer;font-weight:600;font-size:.84rem}
.switch input{appearance:none;width:38px;height:22px;border-radius:12px;background:var(--col-bg);border:1px solid var(--border);position:relative;cursor:pointer;padding:0;transition:.2s}
.switch input::after{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.35);transition:.2s}
.switch input:checked{background:var(--gold);border-color:var(--gold)} .switch input:checked::after{left:18px}

/* ---------- chips / badges ---------- */
.chip{display:inline-flex;align-items:center;gap:5px;background:var(--chip-bg);color:var(--text);border-radius:20px;padding:2px 9px;font-size:.7rem;font-weight:700;white-space:nowrap}
.badge{display:inline-flex;align-items:center;border-radius:6px;padding:2px 7px;font-size:.66rem;font-weight:800;letter-spacing:.05em;text-transform:uppercase}
.pri-critical{background:var(--magenta);color:#fff} .pri-high{background:var(--gold-light);color:var(--blue)}
.pri-medium{background:var(--cyan);color:var(--blue)} .pri-low{background:var(--col-bg);color:var(--muted);border:1px solid var(--border)}
.tdot{width:8px;height:8px;border-radius:50%;display:inline-block}
.t-feature{background:var(--blue)} [data-theme="dark"] .t-feature{background:#FFFFFF}
.t-bug{background:var(--magenta)} .t-tech_debt{background:var(--gold)} .t-research{background:var(--cyan)}
.status-tag{display:inline-block;border-radius:6px;padding:3px 9px;font-size:.7rem;font-weight:800;letter-spacing:.04em;text-transform:uppercase}
.st-progress{background:var(--cyan);color:var(--blue)} .st-blocked{background:var(--magenta);color:#fff}
.st-done{background:var(--blue);color:var(--bright)} [data-theme="dark"] .st-done{background:#16407A}
.st-planned{background:var(--col-bg);color:var(--muted)} .st-active{background:var(--bright);color:var(--blue)}
.st-pass{background:var(--blue);color:var(--bright)} .st-fail{background:var(--magenta);color:#fff} .st-none{background:var(--col-bg);color:var(--muted)}
[data-theme="dark"] .st-pass{background:var(--bright);color:var(--blue)}

/* ---------- tabs ---------- */
.tabs{display:flex;gap:4px;border-bottom:2px solid var(--border);margin-bottom:16px;overflow-x:auto}
.tab{background:none;border:none;font:inherit;font-weight:700;color:var(--muted);padding:10px 16px;cursor:pointer;border-bottom:3px solid transparent;margin-bottom:-2px;white-space:nowrap}
.tab:hover{color:var(--text)} .tab.active{color:var(--text);border-bottom-color:var(--gold)}

/* ---------- tables ---------- */
table.t{width:100%;border-collapse:separate;border-spacing:0;font-size:.84rem}
table.t th{background:var(--th-bg);color:var(--th-text);text-align:left;padding:9px 12px;font-size:.7rem;letter-spacing:.08em;text-transform:uppercase}
table.t th:first-child{border-radius:9px 0 0 9px} table.t th:last-child{border-radius:0 9px 9px 0}
table.t td{padding:9px 12px;border-bottom:1px solid var(--border);vertical-align:middle}
table.t tr:hover td{background:rgba(182,134,44,.06)}
.table-wrap{overflow-x:auto}

/* ---------- KPI ---------- */
.kpis{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:14px;margin-bottom:16px}
@media(max-width:1100px){.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}}
.kpi{background:var(--surface);border:1px solid var(--border);border-top:4px solid var(--gold);border-radius:var(--radius);padding:14px 16px;box-shadow:var(--card-shadow)}
.kpi .lbl{font-size:.68rem;font-weight:800;letter-spacing:.1em;text-transform:uppercase;color:var(--muted)}
.kpi .val{font-size:2rem;font-weight:800;color:var(--text);line-height:1.1;margin-top:4px}
.kpi .val small{font-size:.9rem;color:var(--muted);font-weight:600;margin-left:3px}
.kpi .val.hl{background:linear-gradient(transparent 62%,var(--bright) 62%);display:inline-block;color:var(--blue)}
[data-theme="dark"] .kpi .val.hl{background:none;color:var(--bright)}
.kpi .hint{font-size:.72rem;color:var(--muted);margin-top:3px}
.meter{height:8px;border-radius:6px;background:var(--col-bg);overflow:hidden;margin-top:8px}
.meter>i{display:block;height:100%;background:var(--gold);border-radius:6px;transition:width .4s}
.meter>i.warn{background:var(--bright)} .meter>i.bad{background:var(--magenta)}

/* ---------- toolbar / filters ---------- */
.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;background:var(--surface);border:1px solid var(--border);border-radius:var(--radius);padding:10px 12px;box-shadow:var(--card-shadow);margin-bottom:14px}
.toolbar .search{position:relative;min-width:230px;flex:1 1 230px;max-width:340px}
.toolbar .search input{padding-left:32px}
.toolbar .search::before{content:"\2315";position:absolute;left:11px;top:50%;transform:translateY(-50%);color:var(--muted);font-size:1rem;pointer-events:none}
.toolbar select{width:auto;min-width:118px;padding:7px 9px;font-size:.82rem}
.filter-count{font-size:.78rem;color:var(--muted);font-weight:600}

/* ---------- alerts ---------- */
.banner{display:flex;align-items:center;gap:14px;padding:12px 16px;border-radius:var(--radius);margin-bottom:14px;border:1px solid var(--border);background:var(--surface);box-shadow:var(--card-shadow)}
.banner.trigger{background:linear-gradient(90deg,var(--bright),#FFE066);color:var(--blue);border-color:var(--bright)}
.banner.trigger .btn{background:var(--blue);color:#fff}
.banner.trigger .btn-ghost{background:transparent!important;color:var(--blue)!important;border:1px solid rgba(8,30,63,.35)}
.banner .big{font-size:1.4rem}

/* ---------- BOARD ---------- */
.board-wrap{overflow-x:auto;padding-bottom:14px}
.board{display:flex;gap:14px;align-items:flex-start;min-width:min-content}
.col{width:clamp(262px,calc((100vw - 100px)/6),320px);flex:0 0 clamp(262px,calc((100vw - 100px)/6),320px);background:var(--col-bg);border-radius:var(--radius);display:flex;flex-direction:column;max-height:calc(100vh - 250px);border:1px solid transparent;transition:border-color .15s,box-shadow .15s}
.col-head{background:var(--blue);color:#fff;border-radius:var(--radius) var(--radius) 0 0;padding:11px 12px;display:flex;align-items:center;gap:8px;position:sticky;top:0}
[data-theme="dark"] .col-head{background:#0B2A54}
.col-head h3{color:inherit;font-size:.86rem;letter-spacing:.02em;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.wip-pill{font-size:.72rem;font-weight:800;border-radius:12px;padding:2px 9px;background:rgba(255,255,255,.16);color:inherit;font-variant-numeric:tabular-nums}
.col-head .mode{font-size:.62rem;font-weight:800;letter-spacing:.08em;text-transform:uppercase;opacity:.75}
.col-head .add-btn{background:rgba(255,255,255,.14);border:none;color:inherit;width:24px;height:24px;border-radius:7px;cursor:pointer;font-size:1rem;line-height:1}
.col-head .add-btn:hover{background:var(--bright);color:var(--blue)}
.col.at-limit .col-head{background:var(--bright);color:var(--blue)}
.col.at-limit .wip-pill{background:rgba(8,30,63,.14)}
.col.over .col-head{background:var(--magenta);color:#fff;animation:flashMag 1.1s ease-in-out infinite}
@keyframes flashMag{0%,100%{background:var(--magenta);box-shadow:0 0 0 0 rgba(204,0,102,.6)}50%{background:#E6007A;box-shadow:0 0 0 6px rgba(204,0,102,0)}}
.col.kind-blocked .col-head{box-shadow:inset 0 -3px 0 var(--magenta)}
.col.kind-done .col-head{box-shadow:inset 0 -3px 0 var(--gold-light)}
.col-body{padding:10px;overflow-y:auto;min-height:90px;flex:1;display:flex;flex-direction:column;gap:10px}
.col.drag-over{border-color:var(--gold);box-shadow:0 0 0 3px rgba(182,134,44,.35)}
.col.drag-over.deny{border-color:var(--magenta);box-shadow:0 0 0 3px rgba(204,0,102,.35)}
.col-empty{color:var(--muted);text-align:center;font-size:.78rem;padding:18px 6px;border:2px dashed var(--border);border-radius:10px}
.col-more{font-size:.76rem;color:var(--muted);text-align:center;padding:4px}

.tc{background:var(--surface);border-radius:10px;border:1px solid var(--border);border-left:4px solid var(--gold);padding:10px 11px 9px;box-shadow:var(--card-shadow);
  cursor:grab;position:relative;transition:transform .12s,box-shadow .12s}
.tc:hover{transform:translateY(-2px);box-shadow:0 6px 18px rgba(8,30,63,.18)}
.tc.dragging{opacity:.4;transform:rotate(2deg)}
.tc.p-critical{border-left-color:var(--magenta)} .tc.p-medium{border-left-color:var(--cyan)} .tc.p-low{border-left-color:#9AA4B5}
.tc.blocked{background:linear-gradient(0deg,rgba(204,0,102,.07),rgba(204,0,102,.07)),var(--surface);outline:1px solid rgba(204,0,102,.5)}
.tc.dim{opacity:.28;filter:grayscale(.6)}
.tc.spot{box-shadow:0 0 0 3px var(--bright),var(--card-shadow)}
.tc-top{display:flex;align-items:center;gap:6px;margin-bottom:5px;flex-wrap:wrap}
.tc-id{font-size:.68rem;font-weight:800;color:var(--accent-text);letter-spacing:.04em;font-variant-numeric:tabular-nums}
.tc-type{font-size:.68rem;color:var(--muted);font-weight:700;display:inline-flex;align-items:center;gap:4px}
.tc-title{font-weight:650;font-size:.86rem;line-height:1.3;color:var(--text);margin-bottom:6px;cursor:pointer;word-break:break-word}
.tc-title:hover{color:var(--accent-text)}
.tc-tags{display:flex;gap:4px;flex-wrap:wrap;margin-bottom:6px}
.tc-tags .chip{font-size:.62rem;padding:1px 7px}
.tc-prog{margin:4px 0 6px}
.tc-prog .lbl{display:flex;justify-content:space-between;font-size:.66rem;color:var(--muted);font-weight:700;margin-bottom:2px}
.tc-prog .meter{height:5px;margin-top:0}
.tc-foot{display:flex;align-items:center;gap:7px;font-size:.7rem;color:var(--muted);flex-wrap:wrap}
.tc-foot .due.overdue{color:var(--magenta);font-weight:800}
.age{border-radius:12px;padding:1px 8px;font-weight:800;font-size:.68rem;background:var(--chip-bg);color:var(--text)}
.age.warn{background:var(--bright);color:var(--blue)} .age.bad{background:var(--magenta);color:#fff}
.dod{font-weight:700;display:inline-flex;align-items:center;gap:3px}
.dod.full{color:var(--accent-text)}
.tc-flag{position:absolute;top:-7px;left:10px;background:var(--magenta);color:#fff;font-size:.6rem;font-weight:800;letter-spacing:.06em;padding:2px 8px;border-radius:5px;text-transform:uppercase}
.tc-flag.stale{background:var(--bright);color:var(--blue)}
.tc-reason{font-size:.7rem;color:var(--magenta);font-weight:700;margin-bottom:5px}
[data-theme="dark"] .tc-reason{color:#FF5CA8}
.tc-actions{display:none;gap:4px;margin-top:8px;padding-top:7px;border-top:1px dashed var(--border);flex-wrap:wrap}
.tc:hover .tc-actions,.tc:focus-within .tc-actions{display:flex}
.qm{background:var(--chip-bg);border:none;border-radius:6px;font:inherit;font-size:.66rem;font-weight:800;padding:3px 8px;color:var(--text);cursor:pointer}
.qm:hover{background:var(--gold);color:var(--blue)}
.ud{display:inline-flex;gap:2px;margin-right:6px}.ud-b{padding:1px 6px;line-height:1.2;font-size:.6rem}.ud-b[disabled]{opacity:.3;cursor:default}.ud-b[disabled]:hover{background:var(--chip-bg);color:var(--text)}
.lane{margin-bottom:18px}
.lane-head{display:flex;align-items:center;gap:10px;background:var(--surface);border:1px solid var(--border);border-left:5px solid var(--gold);border-radius:10px;padding:8px 14px;margin-bottom:8px;position:sticky;left:0;width:fit-content;min-width:320px;box-shadow:var(--card-shadow)}
.lane-head b{font-size:.9rem}
.lane .col{max-height:none} .lane .col-head{display:none}
.lane-heads{display:flex;gap:14px;margin-bottom:6px}
.lane-heads .lh{width:clamp(262px,calc((100vw - 100px)/6),320px);flex:0 0 clamp(262px,calc((100vw - 100px)/6),320px);background:var(--blue);color:#fff;border-radius:10px;padding:7px 12px;font-weight:800;font-size:.78rem;display:flex;justify-content:space-between}
[data-theme="dark"] .lane-heads .lh{background:#0B2A54}
.lane-heads .lh.at-limit{background:var(--bright);color:var(--blue)} .lane-heads .lh.over{background:var(--magenta);animation:flashMag 1.1s infinite}

/* ---------- modal & toast ---------- */
.overlay{position:fixed;inset:0;background:rgba(4,14,31,.62);backdrop-filter:blur(3px);z-index:100;display:flex;align-items:flex-start;justify-content:center;padding:5vh 14px;overflow-y:auto;animation:fade .15s}
@keyframes fade{from{opacity:0}to{opacity:1}}
.modal{background:var(--surface);border-radius:16px;width:min(720px,100%);box-shadow:var(--pop-shadow);overflow:hidden;animation:pop .18s;border:1px solid var(--border)}
.modal.wide{width:min(980px,100%)} .modal.narrow{width:min(480px,100%)}
@keyframes pop{from{transform:translateY(14px) scale(.98);opacity:0}to{transform:none;opacity:1}}
.modal-head{background:var(--blue);color:#fff;padding:15px 20px;display:flex;align-items:center;gap:12px;border-bottom:3px solid var(--gold)}
[data-theme="dark"] .modal-head{background:#0B2A54}
.modal-head h2{color:#fff;flex:1;font-size:1.05rem}
.modal-head .x{background:rgba(255,255,255,.12);border:none;color:#fff;width:30px;height:30px;border-radius:8px;font-size:1.1rem;cursor:pointer}
.modal-head .x:hover{background:var(--bright);color:var(--blue)}
.modal-body{padding:18px 20px;max-height:72vh;overflow-y:auto}
.modal-foot{padding:12px 20px;border-top:1px solid var(--border);display:flex;gap:10px;justify-content:flex-end;background:rgba(8,30,63,.03)}
.toasts{position:fixed;right:18px;bottom:18px;z-index:200;display:flex;flex-direction:column;gap:10px;max-width:min(400px,calc(100vw - 36px))}
.toast{background:var(--blue);color:#fff;border-left:6px solid var(--cyan);border-radius:10px;padding:12px 14px;box-shadow:var(--pop-shadow);display:flex;gap:10px;align-items:flex-start;animation:slideIn .25s;font-size:.85rem}
[data-theme="dark"] .toast{background:#0F2748;border:1px solid var(--border);border-left:6px solid var(--cyan)}
.toast.warning{border-left-color:var(--bright)} .toast.error{border-left-color:var(--magenta)} .toast.success{border-left-color:var(--gold-light)}
.toast b{display:block;margin-bottom:1px}
.toast .tx{background:none;border:none;color:inherit;opacity:.7;cursor:pointer;font-size:1rem;margin-left:auto}
@keyframes slideIn{from{transform:translateX(30px);opacity:0}to{transform:none;opacity:1}}

/* ---------- card detail ---------- */
.detail-grid{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:20px}
@media(max-width:760px){.detail-grid{grid-template-columns:1fr}}
.checklist{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px}
.checklist li{display:flex;gap:9px;align-items:center;padding:6px 8px;border-radius:8px}
.checklist li:hover{background:var(--chip-bg)}
.checklist li.done span{text-decoration:line-through;color:var(--muted)}
.checklist li .del{margin-left:auto;opacity:0;background:none;border:none;color:var(--muted);cursor:pointer}
.checklist li:hover .del{opacity:1}
.kv{display:grid;grid-template-columns:110px 1fr;gap:8px 10px;font-size:.84rem;align-items:center}
.kv dt{color:var(--muted);font-weight:700;font-size:.72rem;text-transform:uppercase;letter-spacing:.06em}
.kv dd{margin:0}
.timeline{list-style:none;margin:0;padding:0 0 0 14px;border-left:2px solid var(--border)}
.timeline li{position:relative;padding:0 0 12px 14px;font-size:.82rem}
.timeline li::before{content:"";position:absolute;left:-21px;top:5px;width:10px;height:10px;border-radius:50%;background:var(--gold);border:2px solid var(--surface)}
.timeline li.t-violation::before,.timeline li.t-block::before,.timeline li.t-override::before{background:var(--magenta)}
.timeline li.t-automation::before{background:var(--cyan)}
.timeline time{display:block;color:var(--muted);font-size:.7rem}
.comment{display:flex;gap:10px;margin-bottom:12px}
.comment .bubble{background:var(--chip-bg);border-radius:4px 12px 12px 12px;padding:8px 12px;flex:1}
.comment .bubble b{font-size:.78rem} .comment .bubble time{color:var(--muted);font-size:.68rem;margin-left:6px}

/* ---------- backlog / iterations ---------- */
.rank-list{display:flex;flex-direction:column;gap:8px}
.rank-row{display:flex;align-items:center;gap:12px;background:var(--surface);border:1px solid var(--border);border-left:4px solid var(--gold);border-radius:10px;padding:9px 12px;box-shadow:var(--card-shadow);cursor:grab}
.rank-row.dragging{opacity:.4}
.rank-row .num{width:28px;height:28px;border-radius:8px;background:var(--blue);color:var(--bright);font-weight:800;display:flex;align-items:center;justify-content:center;font-size:.78rem}
.rank-row .grip{color:var(--muted);font-size:1.1rem;letter-spacing:-3px}
.rank-row .ttl{font-weight:650;flex:1;min-width:0}
.size-btns{display:inline-flex;gap:3px}
.size-btns button{border:1px solid var(--border);background:transparent;color:var(--muted);border-radius:6px;font:inherit;font-size:.66rem;font-weight:800;padding:2px 6px;cursor:pointer}
.size-btns button.on{background:var(--gold);border-color:var(--gold);color:var(--blue)}
.iter{border-left:5px solid var(--gold)} .iter.active{border-left-color:var(--bright);box-shadow:0 0 0 2px rgba(255,204,0,.45),var(--card-shadow)}
.iter.closed{opacity:.75;border-left-color:var(--muted)}

/* ---------- ceremonies ---------- */
.timer-box{background:var(--blue);color:#fff;border-radius:16px;padding:18px 24px;text-align:center;border-bottom:5px solid var(--gold)}
[data-theme="dark"] .timer-box{background:#0B2A54}
.timer-digits{font-size:4.2rem;font-weight:800;font-variant-numeric:tabular-nums;letter-spacing:.02em;line-height:1;color:var(--bright)}
.timer-digits.low{color:#fff;animation:flashMag 1s infinite;border-radius:10px}
.timer-box .lbl{font-size:.7rem;letter-spacing:.16em;text-transform:uppercase;color:var(--gold-light);font-weight:800;margin-bottom:6px}
.person-chips{display:flex;gap:8px;flex-wrap:wrap}
.person{display:flex;align-items:center;gap:8px;padding:6px 14px 6px 6px;border-radius:30px;border:2px solid var(--border);background:var(--surface);cursor:pointer;font-weight:700;transition:.15s}
.person:hover{border-color:var(--gold)} .person.on{background:var(--blue);color:#fff;border-color:var(--bright)}
.retro{display:grid;gap:14px;grid-template-columns:repeat(3,minmax(0,1fr))}
@media(max-width:900px){.retro{grid-template-columns:1fr}}
.retro-col{background:var(--col-bg);border-radius:var(--radius);padding:10px;min-height:260px;display:flex;flex-direction:column;gap:8px}
.retro-col h3{background:var(--blue);color:#fff;border-radius:9px;padding:9px 12px;font-size:.84rem;display:flex;justify-content:space-between;align-items:center;border-bottom:3px solid var(--gold)}
.retro-col.c-a h3{border-bottom-color:var(--bright)} .retro-col.c-b h3{border-bottom-color:var(--cyan)} .retro-col.c-c h3{border-bottom-color:var(--magenta)}
.retro-item{background:var(--surface);border-radius:9px;padding:9px 11px;border:1px solid var(--border);box-shadow:var(--card-shadow);font-size:.84rem}
.retro-item .meta{display:flex;align-items:center;gap:6px;margin-top:6px;font-size:.7rem;color:var(--muted)}

/* ---------- charts ---------- */
.chart{width:100%;height:360px} .chart.tall{height:420px} .chart.sm{height:320px}
.chart-note{font-size:.76rem;color:var(--muted);margin-top:4px}

/* ---------- measure gates ---------- */
.gate{display:flex;justify-content:space-between;align-items:center;gap:16px;background:var(--surface);border:1px solid var(--border);border-left:6px solid var(--muted);border-radius:var(--radius);padding:14px 18px;margin-bottom:12px;box-shadow:var(--card-shadow);flex-wrap:wrap}
.gate.pass{border-left-color:var(--gold)} .gate.fail{border-left-color:var(--magenta)}
.gate .name{font-weight:800} .gate .detail{font-size:.8rem;color:var(--muted);margin-top:2px}
.gate .score{font-size:1.9rem;font-weight:800;font-variant-numeric:tabular-nums}

/* ---------- login ---------- */
.splash{min-height:100vh;display:grid;grid-template-columns:1.1fr 1fr}
@media(max-width:860px){.splash{grid-template-columns:1fr}.splash-art{display:none}}
.splash-art{background:radial-gradient(1200px 600px at 20% 10%,#12356A 0%,var(--blue) 55%,#040E1F 100%);color:#fff;padding:56px;display:flex;flex-direction:column;justify-content:space-between;position:relative;overflow:hidden}
.splash-art::after{content:"";position:absolute;right:-120px;bottom:-120px;width:420px;height:420px;border-radius:50%;border:60px solid rgba(209,166,68,.18)}
.splash-art h1{color:#fff;font-size:2.5rem;line-height:1.1;max-width:520px;margin:30px 0 14px}
.splash-art h1 em{font-style:normal;color:var(--bright)}
.splash-art p{color:rgba(255,255,255,.78);max-width:480px;font-size:1.02rem}
.splash-feats{display:flex;gap:10px;flex-wrap:wrap;z-index:1}
.splash-feats span{border:1px solid rgba(255,255,255,.25);border-radius:20px;padding:5px 13px;font-size:.78rem;font-weight:700;color:var(--gold-light)}
.team{margin-top:22px;z-index:1;position:relative}
.team ul{list-style:none;margin:8px 0 0;padding:0}
.team li{padding:7px 0;border-bottom:1px solid rgba(255,255,255,.14);font-size:.92rem;color:rgba(255,255,255,.82)}
.team li:last-child{border-bottom:none}
.team li b{color:#fff;font-weight:700}
.team-mobile{display:none;margin-top:24px;max-width:420px}
.team-mobile li{color:var(--text);border-bottom-color:var(--border)}
.team-mobile li b{color:var(--text)}
@media(max-width:860px){.team-mobile{display:block}.splash-form{flex-direction:column}}
.splash-form{display:flex;align-items:center;justify-content:center;padding:36px;background:var(--canvas)}
.login-card{width:min(400px,100%);background:var(--surface);border-radius:18px;padding:32px;box-shadow:var(--pop-shadow);border-top:5px solid var(--gold)}
.login-card h2{font-size:1.4rem;margin-bottom:4px}
.login-card .err{background:rgba(204,0,102,.1);color:var(--magenta);border:1px solid rgba(204,0,102,.35);padding:9px 12px;border-radius:9px;margin-top:14px;font-weight:600;font-size:.84rem}

.empty{text-align:center;color:var(--muted);padding:30px}
.legend-dot{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px;vertical-align:-1px}
.ro-note{background:var(--chip-bg);border-radius:9px;padding:6px 12px;font-size:.78rem;font-weight:700;color:var(--muted)}
::-webkit-scrollbar{width:10px;height:10px} ::-webkit-scrollbar-thumb{background:rgba(8,30,63,.25);border-radius:6px}
[data-theme="dark"] ::-webkit-scrollbar-thumb{background:rgba(255,255,255,.22)}
@media print{.app-header,.toolbar,.toasts{display:none}}
"""


def get_css():
    return _vars_block() + _CSS


_CSS += r"""
/* ---------- dropdown menu ---------- */
details.menu{position:relative} details.menu>summary{list-style:none;cursor:pointer} details.menu>summary::-webkit-details-marker{display:none}
.menu-pop{position:absolute;right:0;top:calc(100% + 6px);background:var(--surface);border:1px solid var(--border);border-radius:11px;box-shadow:var(--pop-shadow);min-width:240px;z-index:60;padding:6px}
.menu-pop a{display:block;padding:9px 12px;border-radius:8px;color:var(--text);font-weight:600;font-size:.85rem;text-decoration:none!important}
.menu-pop a:hover{background:var(--bright);color:var(--blue)}
.tc:focus-visible,.btn:focus-visible,.tab:focus-visible,.person:focus-visible{outline:3px solid var(--bright);outline-offset:2px}
.sub-list .row{padding:4px 0}
.hl-row{border-left:4px solid var(--bright);background:rgba(255,204,0,.08)}
.rule-card{display:flex;gap:12px;align-items:center;padding:11px 14px;border:1px solid var(--border);border-left:4px solid var(--cyan);border-radius:10px;background:var(--surface);margin-bottom:8px}
.rule-card.off{opacity:.55;border-left-color:var(--muted)}
.rule-card .if{font-weight:700} .rule-card .arrow{color:var(--accent-text);font-weight:800}
.col-row{display:grid;grid-template-columns:28px minmax(140px,1.4fr) 140px 90px 100px auto;gap:10px;align-items:center;padding:8px 10px;border:1px solid var(--border);border-radius:10px;background:var(--surface);margin-bottom:8px}
.col-row.dragging{opacity:.4}
@media(max-width:900px){.col-row{grid-template-columns:24px 1fr 1fr}}
.col-row .grip{cursor:grab;color:var(--muted);text-align:center;font-size:1.1rem}
.progress-lg{height:12px}
.pill-nav{display:flex;gap:6px;flex-wrap:wrap}
.pill-nav button{border:1px solid var(--border);background:transparent;color:var(--text);border-radius:20px;padding:5px 14px;font:inherit;font-weight:700;font-size:.8rem;cursor:pointer}
.pill-nav button.on{background:var(--blue);color:#fff;border-color:var(--bright)}
[data-theme="dark"] .pill-nav button.on{background:var(--gold-light);color:var(--blue)}
.vote{background:var(--chip-bg);border:none;border-radius:14px;padding:2px 10px;font:inherit;font-weight:800;font-size:.72rem;cursor:pointer;color:var(--text)}
.vote:hover{background:var(--bright);color:var(--blue)}
"""

"""analytics.py -- Scrumban Metrics & Flow Analytics (Plotly).

Every chart is built from the event log + card table via scrumban_engine and
styled in the FIU palette (#081E3F, #B6862C, #00B7D5, #CC0066, #FFCC00).
Charts are returned as plain Plotly JSON dicts so the browser can render them
and re-request them when the user flips between the light and dark themes.
"""
import json
from collections import defaultdict
from datetime import datetime, timedelta, date

import plotly.graph_objects as go

import scrumban_engine as eng
from models import Card, TASK_TYPE_LABELS, now
from theme import plotly_layout, TYPE_COLORS

# colour roles per theme (navy would vanish on the dark canvas)
_LIGHT = {"primary": "#081E3F", "gold": "#B6862C", "cyan": "#00B7D5",
          "magenta": "#CC0066", "bright": "#FFCC00", "muted": "#9AA4B5",
          "mid": "#4A6FA5"}
_DARK = {"primary": "#E9EEF6", "gold": "#D1A644", "cyan": "#00B7D5",
         "magenta": "#FF3D93", "bright": "#FFCC00", "muted": "#6B7C99",
         "mid": "#6F94CC"}

KIND_COLORS_LIGHT = {"backlog": "#C9CFDA", "ready": "#4A6FA5", "active": "#00B7D5",
                     "review": "#B6862C", "blocked": "#CC0066", "done": "#081E3F"}
KIND_COLORS_DARK = {"backlog": "#2C4468", "ready": "#4A6FA5", "active": "#00B7D5",
                    "review": "#D1A644", "blocked": "#FF3D93", "done": "#FFCC00"}


def _pal(theme):
    return _DARK if theme == "dark" else _LIGHT


def _kind_colors(theme):
    return KIND_COLORS_DARK if theme == "dark" else KIND_COLORS_LIGHT


def _base(theme, title, **extra):
    lay = plotly_layout(theme)
    lay["title"] = {"text": title, "x": 0.01, "xanchor": "left",
                    "font": {"size": 14, "family": lay["font"]["family"]}}
    lay.update(extra)
    return lay


def _hex_rgba(hexcolor, a):
    h = hexcolor.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r},{g},{b},{a})"


def _fig_json(fig):
    return json.loads(fig.to_json())


def _empty(theme, title, msg="Not enough data yet"):
    fig = go.Figure()
    fig.update_layout(**_base(theme, title))
    fig.add_annotation(text=msg, showarrow=False, font={"size": 14},
                       xref="paper", yref="paper", x=.5, y=.5, opacity=.6)
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return _fig_json(fig)


# --------------------------------------------------------------------------
# KPI tiles
# --------------------------------------------------------------------------
def kpis(s):
    since = now() - timedelta(days=90)
    done = eng.completed_cards(s, since)
    avg = lambda xs: round(sum(xs) / len(xs), 1) if xs else None
    cyc = [d["cycle_days"] for d in done]
    lead = [d["lead_days"] for d in done]

    # weekly throughput = average completions per week over the last 4 weeks
    four = [d for d in done if d["completed_at"] >= now() - timedelta(days=28)]
    this_week = [d for d in done if d["completed_at"] >= now() - timedelta(days=7)]
    util, used, cap = eng.wip_utilisation(s)
    counts = eng.column_counts(s)
    wip_total = sum(counts.get(c.id, 0) for c in eng.ordered_columns(s)
                    if c.kind in ("active", "review", "blocked"))
    return {
        "avg_cycle": avg(cyc), "avg_lead": avg(lead),
        "weekly_throughput": round(len(four) / 4, 1),
        "throughput_this_week": len(this_week),
        "flow_efficiency": eng.flow_efficiency(s, done),
        "wip_util": util, "wip_used": used, "wip_cap": cap,
        "wip_total": wip_total, "completed_90d": len(done),
        "p85_cycle": round(eng.percentile(cyc, 85), 1) if cyc else None,
    }


# --------------------------------------------------------------------------
# Cumulative Flow Diagram
# --------------------------------------------------------------------------
def fig_cfd(s, theme="light", days=60):
    cols = eng.ordered_columns(s)
    segs = eng.column_segments(s)
    if not segs:
        return _empty(theme, "Cards in each column over time")
    kc = _kind_colors(theme)
    first = min(g["start"] for g in segs).date()
    start = max(first, date.today() - timedelta(days=days))
    day_list = [start + timedelta(days=i) for i in range((date.today() - start).days + 1)]

    counts = {c.id: [0] * len(day_list) for c in cols}
    for g in segs:
        if g["col_id"] not in counts:
            continue
        for i, d in enumerate(day_list):
            eod = datetime(d.year, d.month, d.day, 23, 59, 59)
            if g["start"] <= eod and (g["end"] is None or g["end"] > eod):
                counts[g["col_id"]][i] += 1

    fig = go.Figure()
    # Done sits at the bottom of the stack, Backlog on top.
    for c in reversed(cols):
        color = kc.get(c.kind, "#4A6FA5")
        fig.add_trace(go.Scatter(
            x=day_list, y=counts[c.id], name=c.name, mode="lines",
            stackgroup="flow", line={"width": 1.2, "color": color},
            fillcolor=_hex_rgba(color, 0.78),
            hovertemplate=f"<b>{c.name}</b><br>%{{x|%b %d}}: %{{y}} cards<extra></extra>"))
    fig.update_layout(**_base(theme, "Cards in each column over time", hovermode="x unified"))
    fig.update_yaxes(title_text="Cards")
    fig.update_layout(legend={"orientation": "h", "y": -0.18, "traceorder": "reversed"})
    return _fig_json(fig)


# --------------------------------------------------------------------------
# Cycle time & lead time scatter with percentile lines
# --------------------------------------------------------------------------
def fig_cycle_scatter(s, theme="light"):
    P = _pal(theme)
    done = eng.completed_cards(s, now() - timedelta(days=120))
    if not done:
        return _empty(theme, "How long tasks take")
    xs = [d["completed_at"] for d in done]
    hover = [f"<b>{d['key']}</b> {d['title'][:48]}" for d in done]
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=xs, y=[round(d["cycle_days"], 2) for d in done], mode="markers",
        name="Time to finish (after starting)", text=hover,
        marker={"size": 11, "color": P["primary"] if theme == "light" else P["bright"],
                "line": {"width": 1.5, "color": P["gold"]}},
        hovertemplate="%{text}<br>Time to finish: %{y:.1f} days<br>Done %{x|%b %d}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=xs, y=[round(d["lead_days"], 2) for d in done], mode="markers",
        name="Time from request to done", text=hover,
        marker={"size": 9, "symbol": "diamond", "color": P["cyan"],
                "line": {"width": 1, "color": "#081E3F" if theme == "light" else "#FFFFFF"}},
        hovertemplate="%{text}<br>From request to done: %{y:.1f} days<br>Done %{x|%b %d}<extra></extra>"))

    cyc = [d["cycle_days"] for d in done]
    lines = [(50, P["cyan"], "dot"), (85, P["gold"], "dash"), (95, P["magenta"], "dashdot")]
    x0, x1 = min(xs) - timedelta(days=1), max(xs) + timedelta(days=1)
    for p, color, dash in lines:
        v = eng.percentile(cyc, p)
        fig.add_trace(go.Scatter(
            x=[x0, x1], y=[v, v], mode="lines", name=f"{p}th pct · {v:.1f}d",
            line={"color": color, "width": 2, "dash": dash},
            hovertemplate=f"{p}% of tasks finish within {v:.1f} days<extra></extra>"))
    fig.update_layout(**_base(theme, "How long finished tasks took (days)"))
    fig.update_yaxes(title_text="Days", rangemode="tozero")
    return _fig_json(fig)


def sle_summary(s):
    done = eng.completed_cards(s, now() - timedelta(days=120))
    cyc = [d["cycle_days"] for d in done]
    if not cyc:
        return None
    return {"p50": round(eng.percentile(cyc, 50), 1),
            "p85": round(eng.percentile(cyc, 85), 1),
            "p95": round(eng.percentile(cyc, 95), 1), "n": len(cyc)}


# --------------------------------------------------------------------------
# Throughput run chart
# --------------------------------------------------------------------------
def fig_throughput(s, theme="light", gran="week"):
    P = _pal(theme)
    done = eng.completed_cards(s)
    if not done:
        return _empty(theme, "Tasks finished")
    today = date.today()
    if gran == "day":
        n = 30
        keys = [today - timedelta(days=n - 1 - i) for i in range(n)]
        bucket = lambda d: d
        win, label = 7, "7 day average"
        title = "Tasks finished per day"
    else:
        n = 12
        monday = today - timedelta(days=today.weekday())
        keys = [monday - timedelta(weeks=n - 1 - i) for i in range(n)]
        bucket = lambda d: d - timedelta(days=d.weekday())
        win, label = 3, "3-week moving avg"
        title = "Tasks finished per week"
    counts = defaultdict(int)
    for d in done:
        counts[bucket(d["completed_at"].date())] += 1
    ys = [counts.get(k, 0) for k in keys]
    ma = []
    for i in range(len(ys)):
        w = ys[max(0, i - win + 1): i + 1]
        ma.append(round(sum(w) / len(w), 2))

    fig = go.Figure()
    fig.add_trace(go.Bar(
        x=keys, y=ys, name="Completed", marker={
            "color": P["primary"] if theme == "light" else P["gold"],
            "line": {"color": P["gold"], "width": 1}},
        hovertemplate="%{x|%b %d}: %{y} done<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=keys, y=ma, mode="lines+markers", name=label,
        line={"color": P["bright"] if theme == "dark" else P["gold"], "width": 3},
        marker={"size": 6},
        hovertemplate=label + ": %{y:.1f}<extra></extra>"))
    fig.update_layout(**_base(theme, title))
    fig.update_yaxes(title_text="Tasks", dtick=1 if max(ys) <= 8 else None)
    return _fig_json(fig)


# --------------------------------------------------------------------------
# WIP aging chart
# --------------------------------------------------------------------------
def fig_aging(s, theme="light"):
    P = _pal(theme)
    cols = [c for c in eng.ordered_columns(s) if c.kind in ("active", "review", "blocked")]
    cards = s.query(Card).filter(Card.column_id.in_([c.id for c in cols])).all() if cols else []
    if not cols:
        return _empty(theme, "Age of open cards")
    dwell = eng.dwell_stats(s)
    level_color = {"ok": P["cyan"], "warn": P["bright"], "bad": P["magenta"]}
    level_name = {"ok": "Normal", "warn": "Getting old", "bad": "Not updated"}
    by_col = defaultdict(list)
    for c in cards:
        by_col[c.column_id].append(c)

    fig = go.Figure()
    for lvl in ("ok", "warn", "bad"):
        xs, ys, txt = [], [], []
        for i, col in enumerate(cols):
            lst = by_col.get(col.id, [])
            for j, c in enumerate(lst):
                if eng.aging_level(s, c) != lvl:
                    continue
                off = (j - (len(lst) - 1) / 2) * 0.16
                xs.append(i + off)
                ys.append(round(eng.aging_days(c), 1))
                txt.append(f"<b>{c.key}</b> {c.title[:44]}<br>"
                           f"{c.assignee.display_name if c.assignee else 'Unassigned'}")
        if xs:
            fig.add_trace(go.Scatter(
                x=xs, y=ys, mode="markers", name=level_name[lvl], text=txt,
                marker={"size": 15, "color": level_color[lvl],
                        "line": {"width": 2, "color": "#081E3F" if theme == "light" else "#FFFFFF"}},
                hovertemplate="%{text}<br>%{y:.1f} days in column<extra></extra>"))
    # historical benchmark per column
    first_avg = True
    for i, col in enumerate(cols):
        d = dwell.get(col.id)
        if not d:
            continue
        fig.add_trace(go.Scatter(
            x=[i - 0.38, i + 0.38], y=[d["avg"], d["avg"]], mode="lines",
            name="Usual time in column", showlegend=first_avg, legendgroup="avg",
            line={"color": P["gold"], "width": 3},
            hovertemplate=f"Usual time in {col.name}: {d['avg']:.1f}d<extra></extra>"))
        first_avg = False
    fig.update_layout(**_base(theme, "How long open cards have been in their column"))
    fig.update_xaxes(tickmode="array", tickvals=list(range(len(cols))),
                     ticktext=[c.name for c in cols], range=[-0.6, len(cols) - 0.4])
    fig.update_yaxes(title_text="Days in column", rangemode="tozero")
    return _fig_json(fig)


# --------------------------------------------------------------------------
# Burn-up
# --------------------------------------------------------------------------
def fig_burnup(s, theme="light"):
    P = _pal(theme)
    cards = s.query(Card).all()
    if not cards:
        return _empty(theme, "Work finished")
    start = max(min(c.created_at for c in cards).date(), date.today() - timedelta(days=75))
    days = [start + timedelta(days=i) for i in range((date.today() - start).days + 1)]
    scope, comp = [], []
    for d in days:
        eod = datetime(d.year, d.month, d.day, 23, 59, 59)
        scope.append(sum(1 for c in cards if c.created_at <= eod))
        comp.append(sum(1 for c in cards if c.completed_at and c.completed_at <= eod))
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=days, y=scope, name="All work", mode="lines",
        line={"color": P["primary"] if theme == "light" else P["mid"], "width": 3, "shape": "hv"},
        hovertemplate="All work: %{y}<extra></extra>"))
    fig.add_trace(go.Scatter(
        x=days, y=comp, name="Finished", mode="lines", fill="tozeroy",
        line={"color": P["gold"], "width": 3, "shape": "hv"},
        fillcolor=_hex_rgba(P["gold"] if theme == "light" else P["gold"], 0.25),
        hovertemplate="Finished: %{y}<extra></extra>"))
    # forecast from the last 14 days' pace
    recent = comp[-1] - comp[max(0, len(comp) - 15)]
    pace = recent / 14.0
    if pace > 0 and comp[-1] < scope[-1]:
        need = (scope[-1] - comp[-1]) / pace
        horizon = min(need, 45)                      # keep the chart readable
        end = date.today() + timedelta(days=int(horizon) + 1)
        y_end = min(comp[-1] + pace * (int(horizon) + 1), scope[-1])
        finish = date.today() + timedelta(days=int(need) + 1)
        label = (f"Forecast: scope done ~{finish.strftime('%b %d')}" if need <= 45
                 else f"Forecast pace ({pace * 7:.1f}/wk), scope done after {finish.strftime('%b %d')}")
        fig.add_trace(go.Scatter(
            x=[date.today(), end], y=[comp[-1], y_end], mode="lines", name=label,
            line={"color": P["cyan"], "width": 2.5, "dash": "dash"}))
    fig.update_layout(**_base(theme, "Work finished compared with all work"))
    fig.update_yaxes(title_text="Cards", rangemode="tozero")
    return _fig_json(fig)


# --------------------------------------------------------------------------
# Distribution & bottlenecks
# --------------------------------------------------------------------------
def fig_type_donut(s, theme="light"):
    counts = defaultdict(int)
    for c in s.query(Card).all():
        counts[c.task_type] += 1
    if not counts:
        return _empty(theme, "Work by Task Type")
    keys = [k for k in TASK_TYPE_LABELS if k in counts]
    colors = [TYPE_COLORS[k] if not (theme == "dark" and k == "feature") else "#6F94CC"
              for k in keys]
    fig = go.Figure(go.Pie(
        labels=[TASK_TYPE_LABELS[k] for k in keys], values=[counts[k] for k in keys],
        hole=0.62, marker={"colors": colors,
                           "line": {"color": "#0F2748" if theme == "dark" else "#FFFFFF", "width": 3}},
        textinfo="value", textfont={"color": "#FFFFFF", "size": 13},
        hovertemplate="%{label}: %{value} cards (%{percent})<extra></extra>"))
    total = sum(counts.values())
    fig.update_layout(**_base(theme, "Work by Task Type"),
                      annotations=[{"text": f"<b>{total}</b><br>cards", "showarrow": False,
                                    "font": {"size": 16}}])
    fig.update_layout(legend={"orientation": "h", "y": -0.08})
    return _fig_json(fig)


def fig_assignee_workload(s, theme="light"):
    kc = _kind_colors(theme)
    cards = s.query(Card).all()
    rows = defaultdict(lambda: defaultdict(int))
    for c in cards:
        if c.column.kind in ("backlog", "done"):
            continue
        who = c.assignee.display_name if c.assignee else "Unassigned"
        rows[who][c.column.kind] += 1
    if not rows:
        return _empty(theme, "Assignee Workload")
    names = sorted(rows, key=lambda n: -sum(rows[n].values()))
    labels = {"ready": "Ready", "active": "In progress", "review": "In review", "blocked": "Blocked"}
    fig = go.Figure()
    for kind in ("ready", "active", "review", "blocked"):
        fig.add_trace(go.Bar(
            y=names, x=[rows[n].get(kind, 0) for n in names], orientation="h",
            name=labels[kind], marker={"color": kc[kind]},
            hovertemplate="%{y}: %{x} " + labels[kind].lower() + "<extra></extra>"))
    fig.update_layout(**_base(theme, "Open cards per person"), barmode="stack")
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(dtick=1, title_text="Cards")
    return _fig_json(fig)


def fig_time_per_column(s, theme="light"):
    kc = _kind_colors(theme)
    dwell = eng.dwell_stats(s)
    cols = [c for c in eng.ordered_columns(s) if c.kind != "done" and c.id in dwell]
    if not cols:
        return _empty(theme, "Average Time per Column")
    fig = go.Figure(go.Bar(
        y=[c.name for c in cols], x=[round(dwell[c.id]["avg"], 2) for c in cols],
        orientation="h", marker={"color": [kc.get(c.kind, "#4A6FA5") for c in cols]},
        text=[f"{dwell[c.id]['avg']:.1f}d" for c in cols], textposition="outside",
        customdata=[dwell[c.id]["n"] for c in cols],
        hovertemplate="%{y}: %{x:.1f} days avg (%{customdata} stays)<extra></extra>"))
    fig.update_layout(**_base(theme, "Average days a card spends in each column"))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(title_text="Days")
    return _fig_json(fig)


# --------------------------------------------------------------------------
def build_all(s, theme="light", gran="week"):
    """Everything the Flow Analytics dashboard needs, in one payload."""
    return {
        "kpis": kpis(s), "sle": sle_summary(s),
        "charts": {
            "cfd": fig_cfd(s, theme),
            "cycle": fig_cycle_scatter(s, theme),
            "throughput": fig_throughput(s, theme, gran),
            "aging": fig_aging(s, theme),
            "burnup": fig_burnup(s, theme),
            "types": fig_type_donut(s, theme),
            "workload": fig_assignee_workload(s, theme),
            "columns": fig_time_per_column(s, theme),
        },
    }

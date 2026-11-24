"""exports.py -- getting data in and out.

* ``cards_csv``       board export (one row per card)
* ``board_json``      full board + metrics snapshot
* ``measures_csv``    the Sprint 5 success-measure sheet (weekly sponsor export)
* ``executive_pdf``   branded one-to-two page PDF for stakeholders
* ``import_cards_csv`` bulk-create cards from a CSV
"""
import csv
import io
import json
from datetime import date, datetime

from reportlab.graphics.charts.barcharts import VerticalBarChart
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, KeepTogether,
)

import analytics
import measures
import scrumban_engine as eng
from models import (
    Card, Column, Epic, Event, Iteration, User, COS_LABELS, TASK_TYPE_LABELS,
    PRIORITIES, TASK_TYPES, CLASSES_OF_SERVICE, SIZES, now,
)

NAVY = colors.HexColor("#081E3F")
GOLD = colors.HexColor("#B6862C")
BRIGHT = colors.HexColor("#FFCC00")
CYAN = colors.HexColor("#00B7D5")
MAGENTA = colors.HexColor("#CC0066")
GRAY = colors.HexColor("#E6E6E6")
CANVAS = colors.HexColor("#F4F4F4")

CSV_FIELDS = ["id", "key", "title", "description", "column", "priority", "task_type",
              "class_of_service", "size", "tags", "assignee", "epic", "iteration",
              "due_date", "created_at", "started_at", "completed_at",
              "aging_days", "subtasks_done", "subtasks_total", "dod_done", "dod_total",
              "blocked", "block_reason"]


# --------------------------------------------------------------------------
def cards_csv(s):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_FIELDS)
    for c in s.query(Card).order_by(Card.column_id, Card.rank).all():
        d = eng.card_to_dict(s, c)
        w.writerow([
            c.id, c.key, c.title, c.description or "", c.column.name, c.priority,
            c.task_type, c.class_of_service, c.size or "", ",".join(c.tag_list),
            c.assignee.username if c.assignee else "", c.epic.name if c.epic else "",
            c.iteration.name if c.iteration else "",
            c.due_date.isoformat() if c.due_date else "",
            c.created_at.isoformat(), c.started_at.isoformat() if c.started_at else "",
            c.completed_at.isoformat() if c.completed_at else "",
            d["aging_days"], d["subtasks_done"], d["subtasks_total"],
            d["dod_done"], d["dod_total"], d["blocked"], c.block_reason or "",
        ])
    return buf.getvalue()


def board_json(s):
    cols = eng.ordered_columns(s)
    counts = eng.column_counts(s)
    cards = []
    for c in s.query(Card).order_by(Card.id).all():
        d = eng.card_to_dict(s, c)
        d["subtasks"] = [{"title": x.title, "done": x.done} for x in c.subtasks]
        d["dod"] = [{"text": x.text, "checked": x.checked} for x in c.dod_items]
        d["history"] = [
            {"at": e.timestamp.isoformat(), "type": e.event_type, "user": e.user,
             "from": e.from_col, "to": e.to_col, "detail": e.detail}
            for e in s.query(Event).filter(Event.card_id == c.id).order_by(Event.id)]
        cards.append(d)
    snapshot = analytics.kpis(s)
    return json.dumps({
        "exported_at": now().isoformat(),
        "columns": [col.to_dict(counts.get(col.id, 0)) for col in cols],
        "cards": cards,
        "iterations": [eng.iteration_summary(s, i) for i in s.query(Iteration).all()],
        "metrics": {"kpis": snapshot, "sle": analytics.sle_summary(s),
                    "success_measures": {k: v for k, v in measures.measure_summary(s).items()
                                         if k != "weekly"}},
    }, indent=2, default=str)


def measures_csv(s):
    summary = measures.measure_summary(s)
    weekly = summary["weekly"]
    dau = measures.compute_dau(s, 14)
    from models import Issue
    issues = s.query(Issue).order_by(Issue.id).all()
    m1, m2, m3 = summary["m1"], summary["m2"], summary["m3"]
    ps = lambda ok: "PASS" if ok else "FAIL"
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["measure", "current", "threshold", "status"])
    w.writerow(["Measure 1 - DAU 3+ days/week (%)", m1["pct"], m1["threshold"], ps(m1["pass"])])
    w.writerow(["Measure 2 - self-corrected within 5 min (%)", m2["pct"], m2["threshold"], ps(m2["pass"])])
    w.writerow(["Measure 3 - lag reduction vs baseline (%)",
                m3["pct"] if m3["pct"] is not None else "n/a", m3["threshold"], ps(m3["pass"])])
    w.writerow(["Open critical issues", summary["open_critical_issues"], 0,
                ps(summary["open_critical_issues"] == 0)])
    w.writerow(["Ready for sponsor review", "", "", summary["ready_for_sponsor"]])
    w.writerow([])
    w.writerow(["detail", "value"])
    w.writerow(["baseline_avg_lag_hours", m3["baseline_hours"] or "not recorded"])
    w.writerow(["current_avg_lag_hours", m3["current_hours"]])
    w.writerow(["lag_samples", m3["samples"]])
    w.writerow(["violations", m2["violations"]])
    w.writerow(["corrected_within_5min", m2["corrected_within_5min"]])
    w.writerow(["corrected_eventually", m2["corrected_eventually"]])
    w.writerow([])
    w.writerow(["week_start", "week_end", "active_users", "three_plus_days", "dau_pct"])
    for wk in weekly:
        w.writerow([wk["window_start"], wk["window_end"], wk["active_users"],
                    wk["three_plus_days"], wk["pct"]])
    w.writerow([])
    w.writerow(["day", "dau"])
    for r in dau:
        w.writerow([r["day"], r["users"]])
    w.writerow([])
    w.writerow(["issue", "severity", "resolved"])
    for i in issues:
        w.writerow([i.title, i.severity, bool(i.resolved)])
    return buf.getvalue()


# --------------------------------------------------------------------------
# CSV import
# --------------------------------------------------------------------------
def import_cards_csv(s, text, user):
    """Create cards from CSV text. Only `title` is required.
    Recognised headers (case-insensitive): title, description, priority,
    type|task_type, class_of_service|cos, size, tags, assignee (username or
    name), epic, column, due_date."""
    text = text.lstrip("\ufeff")
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return {"created": 0, "skipped": 0, "errors": ["The file is empty."]}
    reader.fieldnames = [(f or "").strip().lower() for f in reader.fieldnames]
    if "title" not in reader.fieldnames:
        return {"created": 0, "skipped": 0,
                "errors": ["Missing required 'title' column. "
                           f"Found: {', '.join(reader.fieldnames)}"]}

    cols = eng.ordered_columns(s)
    by_name = {c.name.lower(): c for c in cols}
    users = s.query(User).all()
    umap = {}
    for u in users:
        umap[u.username.lower()] = u
        umap[u.display_name.lower()] = u
        umap[u.display_name.split()[0].lower()] = u
    created, skipped, errors = 0, 0, []
    for n, row in enumerate(reader, start=2):
        title = (row.get("title") or "").strip()
        if not title:
            skipped += 1
            continue
        try:
            col_name = (row.get("column") or "").strip().lower()
            column = by_name.get(col_name)
            if col_name and column is None:
                for c in cols:                      # also accept kind names, e.g. "done"
                    if c.kind == col_name:
                        column = c
                        break
            pri = (row.get("priority") or "medium").strip().lower()
            typ = (row.get("type") or row.get("task_type") or "feature").strip().lower().replace(" ", "_")
            cos = (row.get("class_of_service") or row.get("cos") or "standard").strip().lower().replace(" ", "_")
            size = (row.get("size") or "").strip().upper() or None
            epic_name = (row.get("epic") or "").strip()
            epic_id = None
            if epic_name:
                ep = s.query(Epic).filter(Epic.name == epic_name).first()
                if not ep:
                    ep = Epic(name=epic_name)
                    s.add(ep)
                    s.flush()
                epic_id = ep.id
            who = umap.get((row.get("assignee") or "").strip().lower())
            data = {
                "title": title, "description": row.get("description") or "",
                "priority": pri if pri in PRIORITIES else "medium",
                "task_type": typ if typ in TASK_TYPES else "feature",
                "class_of_service": cos if cos in CLASSES_OF_SERVICE else "standard",
                "size": size if size in SIZES else None,
                "tags": row.get("tags") or "",
                "assignee_id": who.id if who else None, "epic_id": epic_id,
                "due_date": (row.get("due_date") or "").strip() or None,
            }
            card = eng.create_card(s, user, data, column=column)
            eng.log_event(s, card.id, user, "import", to_col=card.column,
                          detail="Imported from CSV")
            created += 1
        except ValueError as exc:
            errors.append(f"Row {n}: {exc}")
    return {"created": created, "skipped": skipped, "errors": errors[:20]}


# --------------------------------------------------------------------------
# PDF executive report
# --------------------------------------------------------------------------
def _fmt(v, suffix="", nd=1):
    return "n/a" if v is None else f"{v:.{nd}f}".rstrip("0").rstrip(".") + suffix


def _short(name):
    """Name only, without the team title (e.g. 'Daniel De Varona')."""
    return (name or "").split(" - ")[0].strip()


def _draw_fiu_mark(canvas, x, y, height):
    """Draw the block FIU letters (same shapes as the web logo) with a gold rule.
    (x, y) is the bottom left corner, ``height`` the total height in points."""
    k = height / 56.0

    def pt(px, py):
        return x + px * k, y + height - py * k

    def poly(points):
        p = canvas.beginPath()
        p.moveTo(*pt(*points[0]))
        for q in points[1:]:
            p.lineTo(*pt(*q))
        p.close()
        canvas.drawPath(p, stroke=0, fill=1)

    canvas.setFillColor(colors.white)
    poly([(4, 4), (34, 4), (34, 14), (15, 14), (15, 22), (32, 22), (32, 32), (15, 32), (15, 48), (4, 48)])
    poly([(44, 4), (74, 4), (74, 14), (64, 14), (64, 38), (74, 38), (74, 48), (44, 48),
          (44, 38), (54, 38), (54, 14), (44, 14)])
    u = canvas.beginPath()
    u.moveTo(*pt(84, 4)); u.lineTo(*pt(95, 4)); u.lineTo(*pt(95, 34)); u.lineTo(*pt(113, 34))
    u.lineTo(*pt(113, 4)); u.lineTo(*pt(124, 4)); u.lineTo(*pt(124, 38))
    u.curveTo(*pt(124, 44.7), *pt(120.7, 48), *pt(114, 48))
    u.lineTo(*pt(94, 48))
    u.curveTo(*pt(87.3, 48), *pt(84, 44.7), *pt(84, 38))
    u.close()
    canvas.drawPath(u, stroke=0, fill=1)
    canvas.setFillColor(colors.HexColor("#D1A644"))
    gx, gy = pt(4, 55)
    canvas.rect(gx, gy, 128 * k, 3 * k, stroke=0, fill=1)


def executive_pdf(s, who="", project="FIU Scrumban Board"):
    from xml.sax.saxutils import escape

    FRAME_W = 7.1 * inch          # page width minus the two margins
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=0.7 * inch, rightMargin=0.7 * inch,
                            topMargin=1.45 * inch, bottomMargin=0.8 * inch,
                            title="Team Progress Report")
    ss = getSampleStyleSheet()
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=NAVY, fontName="Helvetica-Bold",
                        fontSize=13, leading=16, spaceBefore=16, spaceAfter=7)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=9.5, leading=13,
                          textColor=colors.HexColor("#333333"))
    small = ParagraphStyle("s", parent=body, fontSize=8, leading=11, textColor=colors.HexColor("#6B7585"))
    cell = ParagraphStyle("cell", parent=body, fontSize=8.5, leading=11)
    head = ParagraphStyle("head", parent=cell, fontName="Helvetica-Bold", textColor=colors.white)
    kval = ParagraphStyle("kval", parent=body, fontName="Helvetica-Bold", fontSize=17, leading=21,
                          textColor=NAVY, alignment=1)
    klbl = ParagraphStyle("klbl", parent=small, fontName="Helvetica-Bold", fontSize=7, leading=9,
                          alignment=1)

    def P(text, style=cell, bold=False, color=None):
        t = escape(str(text))
        if bold:
            t = f"<b>{t}</b>"
        if color:
            t = f'<font color="{color}">{t}</font>'
        return Paragraph(t, style)

    def grid(rows, widths, extra=()):
        """Table with a navy header and light zebra rows. No grid lines."""
        data = [[P(c, head) for c in rows[0]]] + rows[1:]
        t = Table(data, colWidths=widths, repeatRows=1)
        st = [("BACKGROUND", (0, 0), (-1, 0), NAVY),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
              ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CANVAS]),
              ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
              ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5)]
        t.setStyle(TableStyle(st + list(extra)))
        return t

    def page(canvas, doc_):
        canvas.saveState()
        w, h = letter
        canvas.setFillColor(NAVY)
        canvas.rect(0, h - 1.1 * inch, w, 1.1 * inch, stroke=0, fill=1)
        canvas.setFillColor(GOLD)
        canvas.rect(0, h - 1.1 * inch - 3, w, 3, stroke=0, fill=1)
        _draw_fiu_mark(canvas, 0.7 * inch, h - 0.9 * inch, 0.46 * inch)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 15)
        canvas.drawString(2.25 * inch, h - 0.55 * inch, "Team Progress Report")
        canvas.setFont("Helvetica", 9)
        canvas.setFillColor(colors.HexColor("#D1A644"))
        canvas.drawString(2.25 * inch, h - 0.78 * inch,
                          f"{project}   |   created {datetime.now():%b %d, %Y}"
                          + (f"   |   {_short(who)}" if who else ""))
        canvas.setFillColor(colors.HexColor("#6B7585"))
        canvas.setFont("Helvetica", 8)
        canvas.drawRightString(w - 0.7 * inch, 0.45 * inch, f"Page {doc_.page}")
        canvas.drawString(0.7 * inch, 0.45 * inch, "Florida International University  |  Team Task Board")
        canvas.restoreState()

    k = analytics.kpis(s)
    sle = analytics.sle_summary(s)
    summary = measures.measure_summary(s)
    ov = eng.team_overview(s)
    cols = eng.ordered_columns(s)
    counts = eng.column_counts(s)
    story = []

    # --- summary tiles ---
    story.append(Paragraph("Summary", h2))
    tiles = [
        ("AVERAGE DAYS TO FINISH A TASK", _fmt(k["avg_cycle"], " d")),
        ("AVERAGE DAYS FROM REQUEST TO DONE", _fmt(k["avg_lead"], " d")),
        ("TASKS FINISHED PER WEEK", _fmt(k["weekly_throughput"])),
        ("TIME SPENT WORKING", _fmt(k["flow_efficiency"], "%")),
        ("WORK LIMIT IN USE", _fmt(k["wip_util"], "%", 0)),
    ]
    t = Table([[P(x[1], kval) for x in tiles], [P(x[0], klbl) for x in tiles]],
              colWidths=[FRAME_W / 5] * 5, rowHeights=[34, 30])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), CANVAS),
        ("VALIGN", (0, 0), (-1, 0), "BOTTOM"), ("VALIGN", (0, 1), (-1, 1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, 0), 6), ("BOTTOMPADDING", (0, 0), (-1, 0), 2),
        ("TOPPADDING", (0, 1), (-1, 1), 0), ("BOTTOMPADDING", (0, 1), (-1, 1), 6),
        ("LINEABOVE", (0, 0), (-1, 0), 3, GOLD),
    ]))
    story.append(t)
    if sle:
        story.append(Spacer(1, 8))
        story.append(Paragraph(
            f"<b>Typical finish time:</b> half of the tasks are done within <b>{sle['p50']}</b> days, "
            f"85% within <b>{sle['p85']}</b> days and 95% within <b>{sle['p95']}</b> days "
            f"(based on {sle['n']} finished cards).", body))

    # --- tasks finished per week ---
    from collections import defaultdict
    from datetime import timedelta
    done = eng.completed_cards(s)
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    weeks = [monday - timedelta(weeks=7 - i) for i in range(8)]
    cnt = defaultdict(int)
    for d in done:
        cnt[d["completed_at"].date() - timedelta(days=d["completed_at"].weekday())] += 1
    vals = [cnt.get(w, 0) for w in weeks]
    dr = Drawing(500, 160)
    bc = VerticalBarChart()
    bc.x, bc.y, bc.width, bc.height = 34, 24, 450, 108
    bc.data = [vals]
    bc.categoryAxis.categoryNames = [w.strftime("%b %d") for w in weeks]
    bc.categoryAxis.labels.fontSize = 7
    bc.categoryAxis.visibleTicks = 0
    bc.categoryAxis.strokeColor = colors.HexColor("#BFC5D0")
    bc.valueAxis.valueMin = 0
    bc.valueAxis.valueMax = max(max(vals), 3) + 1
    bc.valueAxis.valueStep = 1
    bc.valueAxis.labels.fontSize = 7
    bc.valueAxis.visibleTicks = 0
    bc.valueAxis.strokeColor = colors.HexColor("#BFC5D0")
    bc.bars[0].fillColor = NAVY
    bc.bars[0].strokeColor = None
    bc.barLabels.nudge = 7
    bc.barLabels.fontSize = 7
    bc.barLabelFormat = "%d"
    dr.add(bc)
    dr.add(String(34, 145, "Tasks finished per week (last 8 weeks)", fontSize=9,
                  fontName="Helvetica-Bold", fillColor=NAVY))
    story.append(KeepTogether([Paragraph("Tasks finished each week", h2), dr]))

    # --- success measures ---
    story.append(Paragraph("Success measures", h2))
    m1, m2, m3 = summary["m1"], summary["m2"], summary["m3"]

    def status(ok, has=True):
        return "Met" if ok else ("No data" if not has else "Not met")

    rows = [["Measure", "Now", "Goal", "Result"]]
    items = [
        ("1. People use the board on 3 or more days a week", m1),
        ("2. Work limit breaks fixed within 5 minutes", m2),
        ("3. Less waiting time than in Sprint 1", m3),
    ]
    for label, m in items:
        rows.append([P(label), P(_fmt(m["pct"], "%")), P(f"at least {m['threshold']:.0f}%"),
                     P(status(m["pass"], m["has_data"]))])
    oc = summary["open_critical_issues"]
    rows.append([P("Serious problems still open"), P(str(oc)), P("0"), P("Met" if oc == 0 else "Not met")])
    # make the result column bold and coloured
    for i in range(1, len(rows)):
        txt = rows[i][3].getPlainText()
        rows[i][3] = P(txt, bold=True, color="#081E3F" if txt == "Met" else "#CC0066")
    story.append(grid(rows, [3.5 * inch, 0.9 * inch, 1.4 * inch, 1.3 * inch]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        "Ready for review: <b>%s</b>" % ("Yes" if summary["ready_for_sponsor"] else "Not yet"), body))

    # --- columns and work limits ---
    col_head = Paragraph("Columns and work limits", h2)
    rows = [["Column", "Cards", "Work limit", "Type of limit", "Status"]]
    state_lbl = {"none": "No limit", "ok": "Within limit", "at_limit": "At the limit", "over": "Over the limit"}
    extra = []
    for i, c in enumerate(cols, start=1):
        st = eng.wip_state(c, counts.get(c.id, 0))
        mode = ("Strict" if c.wip_mode == "hard" else "Warning only") if c.wip_limit else "None"
        if st == "over":
            stc = P(state_lbl[st], bold=True, color="#CC0066")
        else:
            stc = P(state_lbl[st])
            if st == "at_limit":
                extra.append(("BACKGROUND", (4, i), (4, i), BRIGHT))
        rows.append([P(c.name), P(counts.get(c.id, 0)), P(c.wip_limit or "None"), P(mode), stc])
    story.append(KeepTogether([col_head, grid(rows, [2.5 * inch, 0.8 * inch, 1.0 * inch, 1.3 * inch, 1.5 * inch], extra)]))

    # --- cards that need attention ---
    story.append(Paragraph("Cards that need attention", h2))
    if not ov["stalled"]:
        story.append(Paragraph("No cards are stuck or blocked. Work is moving well.", body))
    else:
        rows = [["Card", "Column", "Owner", "Days idle", "Reason"]]
        for r in ov["stalled"][:8]:
            reason = "Blocked" if r["blocked"] else "Not updated"
            rows.append([P(f"{r['key']}  {r['title']}"), P(r["col"]), P(_short(r["owner"])),
                         P(f"{r['idle_days']:.1f}"),
                         P(reason, bold=True, color="#CC0066") if r["blocked"] else P(reason)])
        story.append(grid(rows, [2.7 * inch, 1.1 * inch, 1.4 * inch, 0.7 * inch, 1.2 * inch]))
    story.append(Spacer(1, 6))
    story.append(Paragraph(
        f"{ov['blocked']} blocked, {ov['overdue']} overdue, {ov['unassigned']} open cards with no owner, "
        f"{len(ov['overcommitted'])} team member(s) with more cards than the limit of {ov['member_limit']}.", small))

    # --- sprints ---
    its = s.query(Iteration).filter(Iteration.status.in_(("active", "planned"))).order_by(Iteration.start_date).all()
    if its:
        story.append(Paragraph("Sprints", h2))
        rows = [["Sprint", "Status", "Dates", "Progress", "Goal"]]
        for it in its:
            sm = eng.iteration_summary(s, it)
            rows.append([P(it.name), P("In progress" if it.status == "active" else "Planned"),
                         P(f"{it.start_date:%b %d} to {it.end_date:%b %d}"),
                         P(f"{sm['done']} of {sm['total']} done ({sm['pct']}%)"), P(it.goal or "")])
        story.append(grid(rows, [0.9 * inch, 0.9 * inch, 1.3 * inch, 1.3 * inch, 2.7 * inch]))

    doc.build(story, onFirstPage=page, onLaterPages=page)
    return buf.getvalue()

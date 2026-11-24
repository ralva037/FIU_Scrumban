"""app.py -- FIU Scrumban Board: UI routing + JSON API.

Layout of the project
    app.py              this file: pages, JSON API, live updates (Socket.IO)
    models.py           SQLAlchemy / SQLite schema
    scrumban_engine.py  WIP rules, order point, DoD gate, automation, cycle time
    analytics.py        Plotly chart generators + KPI tiles
    measures.py         Sprint 5 success measures (DAU / self-correction / lag)
    exports.py          CSV / JSON / PDF export and CSV import
    theme.py            FIU palette, CSS, logo
    seed_data.py        realistic sample project (first-launch data)

History: Sprint 1-5 built the walking skeleton (login, WIP counters, blocking,
comments, coordinator view, success-measure gates).  This version turns it
into a full Scrumban board while keeping those features.
"""
import os
import sys
from datetime import datetime, timedelta
from functools import wraps

from flask import (
    Flask, Response, g, jsonify, redirect, render_template, request, session,
    url_for,
)
from flask_socketio import SocketIO
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash

import analytics
import exports
import measures
import models
import scrumban_engine as eng
import seed_data
import theme
from models import (
    AutomationRule, Card, Column, Comment, DoDItem, DoDTemplate, Epic, Event,
    Iteration, Issue, Login, Notification, RetroItem, RetroSession, Subtask,
    User, ROLES, ROLE_LABELS, PRIORITIES, TASK_TYPES, TASK_TYPE_LABELS,
    COS_LABELS, SIZES, COLUMN_KINDS, now,
)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "fiu-scrumban-dev-key-change-me")
app.config["MAX_CONTENT_LENGTH"] = 4 * 1024 * 1024
# Which websites may open the live-update connection.  Local use keeps "*".
# On Render the site's own address is used automatically (RENDER_EXTERNAL_URL),
# or set ALLOWED_ORIGINS yourself (comma separated).
_origins = os.environ.get("ALLOWED_ORIGINS") or os.environ.get("RENDER_EXTERNAL_URL") or "*"
if _origins != "*":
    _origins = [o.strip() for o in _origins.split(",") if o.strip()]
socketio = SocketIO(app, cors_allowed_origins=_origins, async_mode="threading")


# --------------------------------------------------------------------------
# Plumbing
# --------------------------------------------------------------------------
def db():
    if "s" not in g:
        g.s = models.get_session()
    return g.s


@app.teardown_appcontext
def _close(exc=None):
    models.SessionLocal.remove()


def cur():
    uid = session.get("user_id")
    return db().get(User, uid) if uid else None


def err(msg, status=400, **extra):
    return jsonify(dict(ok=False, error=msg, **extra)), status


def broadcast(kind="board", who=None):
    """Tell every open browser that something changed."""
    u = who or cur()
    socketio.emit("board_changed", {"kind": kind, "by": u.display_name if u else "someone",
                                    "by_id": u.id if u else None})


def login_required(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("user_id") or cur() is None:
            session.clear()
            if request.path.startswith("/api/"):
                return err("Please sign in again.", 401)
            return redirect(url_for("login"))
        return f(*a, **k)
    return w


def need(action):
    def deco(f):
        @wraps(f)
        @login_required
        def w(*a, **k):
            if not eng.can(db(), cur(), action):
                if request.path.startswith("/api/"):
                    return err("Your role doesn't allow that action.", 403, code="forbidden")
                return render_template("forbidden.html", page=""), 403
            return f(*a, **k)
        return w
    return deco


@app.errorhandler(ValueError)
def _bad_value(e):
    db().rollback()
    return err(str(e), 400)


@app.context_processor
def inject_globals():
    ctx = {"logo": theme.logo_html, "ROLE_LABELS": ROLE_LABELS, "palette": theme.PALETTE}
    uid = session.get("user_id")
    if uid:
        s = db()
        u = s.get(User, uid)
        if u:
            unread = s.query(Notification).filter(
                Notification.created_at > (u.notif_seen_at or datetime(2000, 1, 1)),
                (Notification.user_id.is_(None)) | (Notification.user_id == u.id)).count()
            ctx.update(user=u, perms=eng.permission_map(s, u), flat=eng.is_flat(s), unread=unread)
    return ctx


@app.route("/theme.css")
def theme_css():
    r = Response(theme.get_css(), mimetype="text/css")
    r.headers["Cache-Control"] = "no-cache"
    return r


# --------------------------------------------------------------------------
# Auth
# --------------------------------------------------------------------------
@app.route("/login", methods=["GET", "POST"])
def login():
    s = db()
    error = None
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        u = s.query(User).filter(func.lower(User.username) == username.lower()).first()
        if u and check_password_hash(u.password_hash, password):
            session.clear()
            session["user_id"] = u.id
            s.add(Login(user_id=u.id, timestamp=now()))
            s.commit()
            return redirect(url_for("board"))
        error = "Invalid username or password."
    return render_template("login.html", error=error)


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------
@app.route("/")
@login_required
def board():
    return render_template("board.html", page="board", sizes=SIZES,
                           type_labels=TASK_TYPE_LABELS, cos_labels=COS_LABELS,
                           priorities=PRIORITIES)


@app.route("/card/<int:card_id>")
@login_required
def card_page(card_id):
    return redirect(url_for("board", card=card_id))


@app.route("/backlog")
@login_required
def backlog_page():
    return render_template("backlog.html", page="backlog", sizes=SIZES,
                           type_labels=TASK_TYPE_LABELS, cos_labels=COS_LABELS,
                           priorities=PRIORITIES)


@app.route("/iterations")
@login_required
def iterations_page():
    return render_template("iterations.html", page="iterations")


@app.route("/ceremonies")
@login_required
def ceremonies_page():
    return render_template("ceremonies.html", page="ceremonies")


@app.route("/metrics")
@login_required
def metrics_page():
    return render_template("metrics.html", page="metrics")


@app.route("/my")
@login_required
def my_view():
    s = db()
    u = cur()
    mine = s.query(Card).filter(Card.assignee_id == u.id).all()
    mine.sort(key=lambda c: (c.column.position, c.rank))
    rows = [eng.card_to_dict(s, c) for c in mine]
    open_rows = [r for r in rows if r["column_kind"] != "done"]
    overdue = [r for r in open_rows if r["overdue"]]
    blocked = [r for r in open_rows if r["blocked"]]
    cols = {c.id: c.name for c in eng.ordered_columns(s)}
    it = s.query(Iteration).filter_by(status="active").first()
    its = eng.iteration_summary(s, it) if it else None
    total = s.query(Card).count()
    done = sum(1 for c in s.query(Card).all() if c.column.kind == "done")
    return render_template(
        "my.html", page="my", rows=rows, open_rows=open_rows, overdue=overdue,
        blocked=blocked, cols=cols, iteration=its,
        progress=round(done / total * 100) if total else 0, total=total, done=done,
        mine_done=len(rows) - len(open_rows),
        limit=eng.get_int(s, "member_wip_limit"),
        active_count=sum(1 for r in open_rows if r["column_kind"] in ("active", "review", "blocked")))


@app.route("/coordinator")
@need("view_overview")
def coordinator():
    s = db()
    ov = eng.team_overview(s)
    summary = measures.measure_summary(s)
    cols = eng.ordered_columns(s)
    counts = eng.column_counts(s)
    colinfo = [dict(name=c.name, kind=c.kind, count=counts.get(c.id, 0), limit=c.wip_limit,
                    mode=c.wip_mode, state=eng.wip_state(c, counts.get(c.id, 0))) for c in cols]
    return render_template("coordinator.html", page="coordinator", ov=ov, summary=summary,
                           colinfo=colinfo, op=eng.order_point_status(s),
                           violations=s.query(Event).filter_by(event_type="violation",
                                                               resolved_at=None).count())


@app.route("/settings")
@need("manage_settings")
def settings_page():
    return render_template("settings.html", page="settings", kinds=COLUMN_KINDS,
                           roles=ROLES, type_labels=TASK_TYPE_LABELS,
                           priorities=PRIORITIES, triggers=eng.TRIGGERS, actions=eng.ACTIONS)


# --------------------------------------------------------------------------
# Board API
# --------------------------------------------------------------------------
def _meta(s):
    return {
        "users": [u.to_dict() for u in s.query(User).order_by(User.display_name).all()],
        "epics": [{"id": e.id, "name": e.name} for e in s.query(Epic).order_by(Epic.name).all()],
        "iterations": [{"id": i.id, "name": i.name, "status": i.status}
                       for i in s.query(Iteration).filter(Iteration.status != "closed")
                       .order_by(Iteration.start_date).all()],
    }


@app.get("/api/board")
@login_required
def api_board():
    s = db()
    if eng.sweep_time_rules(s):
        s.commit()
    cols = eng.ordered_columns(s)
    counts = eng.column_counts(s)
    ccount = {r[0]: r[1] for r in s.query(Comment.card_id, func.count(Comment.id))
              .group_by(Comment.card_id).all()}
    cards = s.query(Card).order_by(Card.rank, Card.id).all()
    u = cur()
    return jsonify({
        "ok": True,
        "columns": [dict(c.to_dict(counts.get(c.id, 0)),
                         state=eng.wip_state(c, counts.get(c.id, 0))) for c in cols],
        "cards": [eng.card_to_dict(s, c, ccount) for c in cards],
        "order_point": eng.order_point_status(s),
        "settings": eng.all_settings(s),
        "perms": eng.permission_map(s, u),
        "me": u.to_dict(), "flat": eng.is_flat(s),
        **_meta(s),
    })


@app.post("/api/cards")
@need("create_card")
def api_create_card():
    s = db()
    data = request.get_json(force=True) or {}
    col = s.get(Column, int(data["column_id"])) if data.get("column_id") else None
    if col is not None and col.kind not in ("backlog", "ready"):
        col = None        # new work enters through the backlog or sprint-ready column
    if col is not None and col.wip_limit and len(col.cards) >= col.wip_limit and col.wip_mode == "hard":
        return err(f"'{col.name}' is at its work limit.", 409, code="wip_blocked")
    card = eng.create_card(s, cur(), data, column=col)
    s.commit()
    broadcast("create")
    return jsonify(ok=True, card=eng.card_to_dict(s, card))


@app.get("/api/cards/<int:cid>")
@login_required
def api_card(cid):
    s = db()
    c = s.get(Card, cid)
    if not c:
        return err("Card not found.", 404)
    d = eng.card_to_dict(s, c)
    d["subtasks"] = [{"id": x.id, "title": x.title, "done": x.done} for x in c.subtasks]
    d["dod"] = [{"id": x.id, "text": x.text, "checked": x.checked, "source": x.source}
                for x in c.dod_items]
    d["comment_list"] = [{"id": x.id, "author": x.user.display_name, "initials": x.user.initials,
                          "body": x.body, "at": x.timestamp.isoformat()} for x in c.comments]
    evs = (s.query(Event).filter(Event.card_id == cid)
           .order_by(Event.timestamp.desc(), Event.id.desc()).limit(80).all())
    d["events"] = [{"id": e.id, "type": e.event_type, "user": e.user, "detail": e.detail,
                    "from": e.from_col, "to": e.to_col, "at": e.timestamp.isoformat()} for e in evs]
    d["column_name"] = c.column.name
    return jsonify(ok=True, card=d)


@app.patch("/api/cards/<int:cid>")
@need("edit_card")
def api_edit_card(cid):
    s = db()
    c = s.get(Card, cid)
    if not c:
        return err("Card not found.", 404)
    changes = eng.edit_card(s, c, cur(), request.get_json(force=True) or {})
    if changes:
        s.commit()
        broadcast("edit")
    return jsonify(ok=True, card=eng.card_to_dict(s, c))


@app.delete("/api/cards/<int:cid>")
@need("delete_card")
def api_delete_card(cid):
    s = db()
    c = s.get(Card, cid)
    if not c:
        return err("Card not found.", 404)
    col, title = c.column, c.title
    eng.log_event(s, c.id, cur(), "delete", col, None, detail=f"Deleted '{title}'")
    s.delete(c)
    s.flush()
    eng._resolve_corrections(s, col, cur(), c)
    s.commit()
    broadcast("delete")
    return jsonify(ok=True)


@app.post("/api/cards/<int:cid>/move")
@need("move_card")
def api_move(cid):
    s = db()
    c = s.get(Card, cid)
    data = request.get_json(force=True) or {}
    to = s.get(Column, int(data.get("to_col_id") or 0))
    if not c or not to:
        return err("Card or column not found.", 404)
    res = eng.move_card(s, c, to, cur(), position=data.get("position"),
                        override_reason=data.get("override_reason"))
    if not res["ok"]:
        s.rollback()
        code = 409 if res.get("code") in ("wip_blocked", "override_reason") else 422
        if res.get("code") == "forbidden":
            code = 403
        return jsonify(res), code
    s.commit()
    broadcast("move")
    if res.get("planning_trigger"):
        socketio.emit("planning_trigger", {})
    return jsonify(res)


@app.post("/api/cards/<int:cid>/block")
@need("edit_card")
def api_block(cid):
    s = db()
    c = s.get(Card, cid)
    eng.block_card(s, c, cur(), (request.get_json(force=True) or {}).get("reason"))
    s.commit()
    broadcast("block")
    return jsonify(ok=True)


@app.post("/api/cards/<int:cid>/unblock")
@need("edit_card")
def api_unblock(cid):
    s = db()
    c = s.get(Card, cid)
    eng.unblock_card(s, c, cur())
    s.commit()
    broadcast("block")
    return jsonify(ok=True)


@app.post("/api/cards/<int:cid>/comments")
@need("comment")
def api_comment(cid):
    s = db()
    body = ((request.get_json(force=True) or {}).get("body") or "").strip()
    if not body:
        return err("Write something first.")
    s.add(Comment(card_id=cid, user_id=cur().id, body=body))
    eng.log_event(s, cid, cur(), "comment", detail=body[:140])
    s.commit()
    broadcast("comment")
    return jsonify(ok=True)


# ---- subtasks ----
@app.post("/api/cards/<int:cid>/subtasks")
@need("edit_card")
def api_add_subtask(cid):
    s = db()
    c = s.get(Card, cid)
    title = ((request.get_json(force=True) or {}).get("title") or "").strip()
    if not title:
        return err("Subtask needs a title.")
    c.subtasks.append(Subtask(title=title))
    eng.log_event(s, cid, cur(), "subtask", detail=f"Added subtask: {title}")
    s.commit()
    broadcast("edit")
    return jsonify(ok=True)


@app.patch("/api/subtasks/<int:sid>")
@need("edit_card")
def api_subtask(sid):
    s = db()
    st = s.get(Subtask, sid)
    data = request.get_json(force=True) or {}
    if "done" in data:
        st.done = bool(data["done"])
        eng.log_event(s, st.card_id, cur(), "subtask",
                      detail=f"{'Checked' if st.done else 'Unchecked'}: {st.title}")
        if st.done:
            eng.run_rules(s, "all_subtasks_done", card=st.card, user=cur())
    if "title" in data and data["title"].strip():
        st.title = data["title"].strip()
    s.commit()
    broadcast("edit")
    return jsonify(ok=True)


@app.delete("/api/subtasks/<int:sid>")
@need("edit_card")
def api_del_subtask(sid):
    s = db()
    st = s.get(Subtask, sid)
    if st:
        s.delete(st)
        s.commit()
        broadcast("edit")
    return jsonify(ok=True)


# ---- per-card Definition of Done ----
@app.post("/api/cards/<int:cid>/dod")
@need("edit_card")
def api_add_dod(cid):
    s = db()
    c = s.get(Card, cid)
    text = ((request.get_json(force=True) or {}).get("text") or "").strip()
    if not text:
        return err("Checklist item needs text.")
    c.dod_items.append(DoDItem(text=text, source="card"))
    eng.log_event(s, cid, cur(), "dod", detail=f"Added checklist item: {text}")
    s.commit()
    broadcast("edit")
    return jsonify(ok=True)


@app.patch("/api/dod/<int:did>")
@need("edit_card")
def api_dod(did):
    s = db()
    d = s.get(DoDItem, did)
    data = request.get_json(force=True) or {}
    if "checked" in data:
        d.checked = bool(data["checked"])
        eng.log_event(s, d.card_id, cur(), "dod",
                      detail=f"Checklist item {'checked' if d.checked else 'unchecked'}: {d.text}")
    s.commit()
    broadcast("edit")
    return jsonify(ok=True)


@app.delete("/api/dod/<int:did>")
@need("edit_card")
def api_del_dod(did):
    s = db()
    d = s.get(DoDItem, did)
    if d:
        s.delete(d)
        s.commit()
        broadcast("edit")
    return jsonify(ok=True)


@app.post("/api/cards/<int:cid>/dod/apply")
@need("edit_card")
def api_apply_dod(cid):
    s = db()
    c = s.get(Card, cid)
    eng.apply_dod_templates(s, c)
    s.commit()
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Backlog & on-demand planning
# --------------------------------------------------------------------------
@app.get("/api/backlog")
@login_required
def api_backlog():
    s = db()
    backlog_ids = [c.id for c in eng.columns_by_kind(s, "backlog")]
    ready_ids = [c.id for c in eng.columns_by_kind(s, "ready")]
    q = s.query(Card).filter(Card.column_id.in_(backlog_ids)).order_by(Card.rank, Card.id)
    ready = s.query(Card).filter(Card.column_id.in_(ready_ids)).order_by(Card.rank, Card.id)
    return jsonify(ok=True, backlog=[eng.card_to_dict(s, c) for c in q],
                   ready=[eng.card_to_dict(s, c) for c in ready],
                   order_point=eng.order_point_status(s), **_meta(s))


@app.post("/api/backlog/rank")
@need("rank_backlog")
def api_rank():
    s = db()
    ids = [int(x) for x in (request.get_json(force=True) or {}).get("ordered_ids", [])]
    eng.set_rank_order(s, ids)
    if ids:
        eng.log_event(s, ids[0], cur(), "rank", detail="Backlog order changed")
    s.commit()
    broadcast("rank")
    return jsonify(ok=True)


@app.post("/api/backlog/replenish")
@need("move_card")
def api_replenish():
    """Planning meeting outcome: move the chosen cards into Ready to Start, in order."""
    s = db()
    ids = [int(x) for x in (request.get_json(force=True) or {}).get("card_ids", [])]
    op = eng.order_point_status(s)
    target = s.get(Column, op["ready_column_id"]) if op["ready_column_id"] else None
    if not target:
        return err("There is no Ready to Start column on this board.")
    moved, problems = 0, []
    for cid in ids:
        c = s.get(Card, cid)
        if not c:
            continue
        r = eng.move_card(s, c, target, cur())
        if r["ok"]:
            moved += 1
        else:
            problems.append(f"{c.key}: {r['error']}")
    s.commit()
    broadcast("replenish")
    return jsonify(ok=True, moved=moved, problems=problems)


# --------------------------------------------------------------------------
# Columns (admin)
# --------------------------------------------------------------------------
@app.post("/api/columns")
@need("manage_columns")
def api_add_column():
    s = db()
    d = request.get_json(force=True) or {}
    kind = d.get("kind") if d.get("kind") in COLUMN_KINDS else "active"
    lim = d.get("wip_limit")
    col = eng.add_column(s, d.get("name"), kind, int(lim) if lim not in (None, "") else None,
                         d.get("wip_mode") or "hard", cur())
    s.commit()
    broadcast("columns")
    return jsonify(ok=True, id=col.id)


@app.patch("/api/columns/<int:col_id>")
@need("manage_columns")
def api_update_column(col_id):
    s = db()
    col = s.get(Column, col_id)
    if not col:
        return err("Column not found.", 404)
    eng.update_column(s, col, request.get_json(force=True) or {}, cur())
    s.commit()
    broadcast("columns")
    return jsonify(ok=True)


@app.post("/api/columns/reorder")
@need("manage_columns")
def api_reorder_columns():
    s = db()
    eng.reorder_columns(s, [int(x) for x in (request.get_json(force=True) or {}).get("ordered_ids", [])])
    s.commit()
    broadcast("columns")
    return jsonify(ok=True)


@app.delete("/api/columns/<int:col_id>")
@need("manage_columns")
def api_delete_column(col_id):
    s = db()
    col = s.get(Column, col_id)
    if not col:
        return err("Column not found.", 404)
    mv = request.args.get("move_to", type=int)
    eng.delete_column(s, col, mv, cur())
    s.commit()
    broadcast("columns")
    return jsonify(ok=True)


@app.get("/api/settings")
@login_required
def api_get_settings():
    s = db()
    cols = eng.ordered_columns(s)
    counts = eng.column_counts(s)
    return jsonify(
        ok=True, settings=eng.all_settings(s), triggers=eng.TRIGGERS, actions=eng.ACTIONS,
        columns=[c.to_dict(counts.get(c.id, 0)) for c in cols],
        templates=[{"id": t.id, "name": t.name, "task_type": t.task_type, "items": t.items}
                   for t in s.query(DoDTemplate).order_by(DoDTemplate.id)],
        rules=[{"id": r.id, "name": r.name, "trigger": r.trigger,
                "trigger_value": r.trigger_value, "column_id": r.column_id,
                "action": r.action, "action_value": r.action_value,
                "enabled": r.enabled, "fired": r.fired_count}
               for r in s.query(AutomationRule).order_by(AutomationRule.id)],
        users=[u.to_dict() for u in s.query(User).order_by(User.id)])


@app.put("/api/settings")
@need("manage_settings")
def api_put_settings():
    s = db()
    data = request.get_json(force=True) or {}
    for k, v in data.items():
        if k not in eng.DEFAULT_SETTINGS:
            continue
        if k == "flat_mode":
            v = "1" if v in (True, 1, "1", "true") else "0"
        else:
            try:
                v = str(max(0, int(v)))
            except (TypeError, ValueError):
                return err(f"'{k}' must be a whole number.")
        eng.set_setting(s, k, v)
    s.commit()
    broadcast("settings")
    return jsonify(ok=True, settings=eng.all_settings(s))


@app.post("/api/dod-templates")
@need("manage_settings")
def api_add_tpl():
    s = db()
    d = request.get_json(force=True) or {}
    tt = d.get("task_type") or None
    if tt and tt not in TASK_TYPES:
        return err("Unknown task type.")
    t = DoDTemplate(name=(d.get("name") or "New template").strip(), task_type=tt,
                    items=d.get("items") or "")
    s.add(t)
    s.commit()
    return jsonify(ok=True, id=t.id)


@app.patch("/api/dod-templates/<int:tid>")
@need("manage_settings")
def api_edit_tpl(tid):
    s = db()
    t = s.get(DoDTemplate, tid)
    d = request.get_json(force=True) or {}
    for f in ("name", "items"):
        if f in d:
            setattr(t, f, d[f])
    if "task_type" in d:
        t.task_type = d["task_type"] or None
    s.commit()
    return jsonify(ok=True)


@app.delete("/api/dod-templates/<int:tid>")
@need("manage_settings")
def api_del_tpl(tid):
    s = db()
    t = s.get(DoDTemplate, tid)
    if t:
        s.delete(t)
        s.commit()
    return jsonify(ok=True)


# ---- automation rules ----
@app.post("/api/rules")
@need("manage_rules")
def api_add_rule():
    s = db()
    d = request.get_json(force=True) or {}
    if d.get("trigger") not in eng.TRIGGERS or d.get("action") not in eng.ACTIONS:
        return err("Pick a valid trigger and action.")
    if d["trigger"] in ("aging_over", "due_within"):
        try:
            float(d.get("trigger_value"))
        except (TypeError, ValueError):
            return err("This trigger needs a number of days.")
    if d["trigger"] == "moved_to_column" and not d.get("column_id"):
        return err("Choose the column that triggers this rule.")
    r = AutomationRule(
        name=(d.get("name") or "").strip() or eng.TRIGGERS[d["trigger"]],
        trigger=d["trigger"], trigger_value=str(d.get("trigger_value") or ""),
        column_id=int(d["column_id"]) if d.get("column_id") else None,
        action=d["action"], action_value=d.get("action_value") or "", enabled=True)
    s.add(r)
    s.commit()
    return jsonify(ok=True, id=r.id)


@app.patch("/api/rules/<int:rid>")
@need("manage_rules")
def api_edit_rule(rid):
    s = db()
    r = s.get(AutomationRule, rid)
    d = request.get_json(force=True) or {}
    if "enabled" in d:
        r.enabled = bool(d["enabled"])
    if "name" in d and d["name"].strip():
        r.name = d["name"].strip()
    s.commit()
    return jsonify(ok=True)


@app.delete("/api/rules/<int:rid>")
@need("manage_rules")
def api_del_rule(rid):
    s = db()
    r = s.get(AutomationRule, rid)
    if r:
        s.delete(r)
        s.commit()
    return jsonify(ok=True)


@app.post("/api/rules/run")
@need("manage_rules")
def api_run_rules():
    s = db()
    n = eng.sweep_time_rules(s, force=True)
    s.commit()
    broadcast("rules")
    return jsonify(ok=True, fired=n)


# ---- users (admin) ----
@app.post("/api/users")
@need("manage_settings")
def api_add_user():
    s = db()
    d = request.get_json(force=True) or {}
    uname = (d.get("username") or "").strip().lower()
    if not uname or not (d.get("name") or "").strip():
        return err("Username and display name are required.")
    if s.query(User).filter(func.lower(User.username) == uname).first():
        return err("That username is taken.")
    role = d.get("role") if d.get("role") in ROLES else "developer"
    team = s.query(models.Team).first()
    u = User(username=uname, display_name=d["name"].strip(), role=role,
             password_hash=generate_password_hash(d.get("password") or "password"),
             team_id=team.id if team else None)
    s.add(u)
    s.commit()
    return jsonify(ok=True)


@app.patch("/api/users/<int:uid>")
@need("manage_settings")
def api_edit_user(uid):
    s = db()
    u = s.get(User, uid)
    role = (request.get_json(force=True) or {}).get("role")
    if role not in ROLES:
        return err("Unknown role.")
    if u.role == "admin" and role != "admin" and s.query(User).filter_by(role="admin").count() <= 1:
        return err("The board needs at least one Admin.")
    u.role = role
    s.commit()
    broadcast("settings")
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Iterations
# --------------------------------------------------------------------------
@app.get("/api/iterations")
@login_required
def api_iterations():
    s = db()
    its = s.query(Iteration).order_by(Iteration.start_date.desc()).all()
    return jsonify(ok=True, iterations=[eng.iteration_summary(s, i) for i in its],
                   default_weeks=eng.get_int(s, "iteration_weeks"))


@app.get("/api/iterations/<int:iid>")
@login_required
def api_iteration(iid):
    s = db()
    it = s.get(Iteration, iid)
    cards = s.query(Card).filter(Card.iteration_id == iid).order_by(Card.column_id, Card.rank).all()
    return jsonify(ok=True, iteration=eng.iteration_summary(s, it),
                   cards=[eng.card_to_dict(s, c) for c in cards])


def _dates(d):
    try:
        return (datetime.strptime(d["start_date"], "%Y-%m-%d").date(),
                datetime.strptime(d["end_date"], "%Y-%m-%d").date())
    except (KeyError, ValueError):
        raise ValueError("Start and end dates are required (YYYY-MM-DD).")


@app.post("/api/iterations")
@need("manage_iterations")
def api_add_iteration():
    s = db()
    d = request.get_json(force=True) or {}
    st, en = _dates(d)
    it = eng.create_iteration(s, d.get("name") or "Sprint", d.get("goal"), st, en)
    s.commit()
    broadcast("iteration")
    return jsonify(ok=True, id=it.id)


@app.patch("/api/iterations/<int:iid>")
@need("manage_iterations")
def api_edit_iteration(iid):
    s = db()
    it = s.get(Iteration, iid)
    d = request.get_json(force=True) or {}
    if "name" in d and d["name"].strip():
        it.name = d["name"].strip()
    if "goal" in d:
        it.goal = d["goal"]
    if "start_date" in d or "end_date" in d:
        st, en = _dates({"start_date": d.get("start_date", it.start_date.isoformat()),
                         "end_date": d.get("end_date", it.end_date.isoformat())})
        eng.validate_iteration(st, en)
        it.start_date, it.end_date = st, en
    s.commit()
    broadcast("iteration")
    return jsonify(ok=True)


@app.post("/api/iterations/<int:iid>/start")
@need("manage_iterations")
def api_start_iteration(iid):
    s = db()
    eng.start_iteration(s, s.get(Iteration, iid), cur())
    s.commit()
    broadcast("iteration")
    return jsonify(ok=True)


@app.post("/api/iterations/<int:iid>/close")
@need("manage_iterations")
def api_close_iteration(iid):
    s = db()
    it = s.get(Iteration, iid)
    res = eng.close_iteration(s, it, cur(), (request.get_json(silent=True) or {}).get("next_id"))
    s.commit()
    broadcast("iteration")
    return jsonify(ok=True, rolled=res["rolled"], next=res["next"].name if res["next"] else None)


@app.delete("/api/iterations/<int:iid>")
@need("manage_iterations")
def api_del_iteration(iid):
    s = db()
    it = s.get(Iteration, iid)
    if it.status != "planned":
        return err("Only sprints that have not started can be deleted.")
    for c in s.query(Card).filter(Card.iteration_id == iid):
        c.iteration_id = None
    s.delete(it)
    s.commit()
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Ceremonies: retrospectives
# --------------------------------------------------------------------------
RETRO_CATS = {
    "ssc": [("start", "Start"), ("stop", "Stop"), ("continue", "Continue")],
    "wbi": [("well", "What went well"), ("bottleneck", "Problems"), ("action", "Action items")],
}


def _retro_dict(r):
    return {"id": r.id, "name": r.name, "fmt": r.fmt, "created_at": r.created_at.isoformat(),
            "categories": [{"key": k, "label": l} for k, l in RETRO_CATS[r.fmt]],
            "items": [{"id": i.id, "category": i.category, "text": i.text, "author": i.author,
                       "votes": i.votes, "card_id": i.card_id,
                       "card_key": f"SB-{i.card_id:02d}" if i.card_id else None} for i in r.items]}


@app.get("/api/retros")
@login_required
def api_retros():
    s = db()
    rs = s.query(RetroSession).order_by(RetroSession.id.desc()).all()
    return jsonify(ok=True, retros=[{"id": r.id, "name": r.name, "fmt": r.fmt} for r in rs],
                   iterations=_meta(s)["iterations"])


@app.get("/api/retros/<int:rid>")
@login_required
def api_retro(rid):
    r = db().get(RetroSession, rid)
    return jsonify(ok=True, retro=_retro_dict(r))


@app.post("/api/retros")
@need("ceremony")
def api_add_retro():
    s = db()
    d = request.get_json(force=True) or {}
    fmt = d.get("fmt") if d.get("fmt") in RETRO_CATS else "ssc"
    r = RetroSession(name=(d.get("name") or "Team review").strip(), fmt=fmt,
                     iteration_id=d.get("iteration_id") or None)
    s.add(r)
    s.commit()
    return jsonify(ok=True, id=r.id)


@app.post("/api/retros/<int:rid>/items")
@need("ceremony")
def api_retro_item(rid):
    s = db()
    r = s.get(RetroSession, rid)
    d = request.get_json(force=True) or {}
    text = (d.get("text") or "").strip()
    cats = [k for k, _ in RETRO_CATS[r.fmt]]
    if not text or d.get("category") not in cats:
        return err("Write something and pick a column.")
    s.add(RetroItem(session_id=rid, category=d["category"], text=text[:300], author=cur().display_name))
    s.commit()
    broadcast("retro")
    return jsonify(ok=True)


@app.post("/api/retro-items/<int:iid>/vote")
@need("ceremony")
def api_retro_vote(iid):
    s = db()
    i = s.get(RetroItem, iid)
    i.votes += 1
    s.commit()
    broadcast("retro")
    return jsonify(ok=True)


@app.delete("/api/retro-items/<int:iid>")
@need("ceremony")
def api_retro_del(iid):
    s = db()
    i = s.get(RetroItem, iid)
    if i:
        s.delete(i)
        s.commit()
        broadcast("retro")
    return jsonify(ok=True)


@app.post("/api/retro-items/<int:iid>/convert")
@need("create_card")
def api_retro_convert(iid):
    """Turn a retro item (usually an action item) into a Product Backlog card."""
    s = db()
    i = s.get(RetroItem, iid)
    if i.card_id:
        return err("Already converted.")
    card = eng.create_card(s, cur(), {"title": i.text, "priority": "medium", "task_type": "tech_debt",
                                      "tags": "retro,process", "size": "XS"})
    eng.log_event(s, card.id, cur(), "note", to_col=card.column,
                  detail="Created from a team review item")
    i.card_id = card.id
    s.commit()
    broadcast("create")
    return jsonify(ok=True, card=eng.card_to_dict(s, card))


# --------------------------------------------------------------------------
# Analytics & measures
# --------------------------------------------------------------------------
@app.get("/api/analytics")
@login_required
def api_analytics():
    theme_name = "dark" if request.args.get("theme") == "dark" else "light"
    gran = "day" if request.args.get("gran") == "day" else "week"
    return jsonify(ok=True, **analytics.build_all(db(), theme_name, gran))


@app.get("/api/measures")
@login_required
def api_measures():
    s = db()
    sm = measures.measure_summary(s)
    issues = [{"id": i.id, "title": i.title, "severity": i.severity, "resolved": i.resolved,
               "created_at": i.created_at.isoformat()}
              for i in s.query(Issue).order_by(Issue.resolved, Issue.id.desc())]
    return jsonify(ok=True, summary=sm, issues=issues,
                   can_manage=eng.can(s, cur(), "manage_measures"))


@app.post("/api/baseline")
@need("manage_measures")
def api_baseline():
    try:
        v = float((request.get_json(force=True) or {}).get("value"))
        if v <= 0:
            raise ValueError
    except (TypeError, ValueError):
        return err("Baseline must be a positive number of hours.")
    measures.set_baseline(db(), v)
    db().commit()
    return jsonify(ok=True)


@app.post("/api/issues")
@need("manage_measures")
def api_add_issue():
    s = db()
    d = request.get_json(force=True) or {}
    title = (d.get("title") or "").strip()
    if not title:
        return err("Describe the issue.")
    s.add(Issue(title=title, severity=d.get("severity") or "critical"))
    s.commit()
    return jsonify(ok=True)


@app.post("/api/issues/<int:iid>/resolve")
@need("manage_measures")
def api_resolve_issue(iid):
    s = db()
    i = s.get(Issue, iid)
    i.resolved, i.resolved_at = True, now()
    s.commit()
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Notifications
# --------------------------------------------------------------------------
@app.get("/api/notifications")
@login_required
def api_notifications():
    s = db()
    u = cur()
    q = s.query(Notification).filter((Notification.user_id.is_(None)) | (Notification.user_id == u.id))
    items = q.order_by(Notification.id.desc()).limit(20).all()
    seen = u.notif_seen_at or datetime(2000, 1, 1)
    return jsonify(ok=True, unread=sum(1 for n in items if n.created_at > seen),
                   items=[{"id": n.id, "message": n.message, "level": n.level,
                           "card_id": n.card_id, "at": n.created_at.isoformat(),
                           "unread": n.created_at > seen} for n in items])


@app.post("/api/notifications/seen")
@login_required
def api_notifications_seen():
    u = cur()
    u.notif_seen_at = now() + timedelta(seconds=1)
    db().commit()
    return jsonify(ok=True)


# --------------------------------------------------------------------------
# Import / export
# --------------------------------------------------------------------------
def _download(body, mimetype, filename):
    r = Response(body, mimetype=mimetype)
    r.headers["Content-Disposition"] = f"attachment; filename={filename}"
    return r


@app.get("/export/cards.csv")
@login_required
def export_cards():
    return _download(exports.cards_csv(db()), "text/csv", "scrumban_cards.csv")


@app.get("/export/board.json")
@login_required
def export_json():
    return _download(exports.board_json(db()), "application/json", "scrumban_board.json")


@app.get("/export/report.pdf")
@login_required
def export_pdf():
    return _download(exports.executive_pdf(db(), who=cur().display_name),
                     "application/pdf", "team_progress_report.pdf")


@app.get("/export/measures.csv")
@login_required
def export_measures():
    return _download(exports.measures_csv(db()), "text/csv", "trace_export.csv")


@app.get("/export")
@login_required
def export_legacy():
    return redirect(url_for("export_measures"))


@app.get("/export/template.csv")
@login_required
def export_template():
    body = ("title,description,priority,type,class_of_service,size,tags,assignee,epic,column,due_date\n"
            "Example: add print stylesheet,Make advising notes printable,medium,feature,standard,S,"
            "\"print,ui\",christopher,Board Core & Flow Rules,Backlog,\n")
    return _download(body, "text/csv", "scrumban_import_template.csv")


@app.post("/api/import/cards")
@need("import")
def api_import():
    s = db()
    f = request.files.get("file")
    if f is None:
        return err("Choose a CSV file to import.")
    try:
        text = f.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        return err("That file isn't UTF-8 text. Save it as CSV (UTF-8) and try again.")
    res = exports.import_cards_csv(s, text, cur())
    s.commit()
    if res["created"]:
        broadcast("import")
    return jsonify(ok=True, **res)


# --------------------------------------------------------------------------
@app.get("/api/ping")
def ping():
    return jsonify(ok=True)


def bootstrap():
    # On a team computer run.bat sets RESET_ON_START=1, so every launch starts from the
    # clean project data (the online Render service never sets it, so its data is kept).
    if os.environ.get("RESET_ON_START") == "1" or "--reset" in sys.argv:
        seed_data.reset_database()
    seed_data.ensure_seed(models.get_session())
    models.SessionLocal.remove()


bootstrap()

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "5000"))
    socketio.run(app, host="0.0.0.0", port=port, debug=False, allow_unsafe_werkzeug=True)

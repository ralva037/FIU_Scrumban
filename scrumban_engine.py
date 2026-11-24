"""scrumban_engine.py -- the rules of the board.

No Flask in here, no HTML: just the behaviour that makes this a Scrumban
board rather than a pile of sticky notes.

* WIP validation        -- hard / soft limits, manager overrides, violation +
                           self-correction events
* Order-point triggers  -- "To-Do dropped below N, time to replenish"
* Definition of Done    -- templates, per-card checklists, the Done gate
* Aging + cycle time    -- days in column, cycle/lead time, percentiles,
                           per-column dwell time, flow efficiency
* Automation rules      -- small if-this-then-that engine
* Iterations            -- timebox validation and automatic rollover
* Permissions           -- role-based, or "flat team" mode
"""
import json
from collections import defaultdict
from datetime import date, datetime, timedelta

from sqlalchemy import func

from models import (
    AutomationRule, Card, Column, Comment, DoDItem, DoDTemplate, Event,
    Iteration, Notification, Setting, Subtask, User, now,
    CLASSES_OF_SERVICE, PRIORITIES, SIZES, TASK_TYPES,
)

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------
DEFAULT_SETTINGS = {
    "flat_mode": "0",          # 1 = self-organising team, anyone can pull/prioritise
    "order_point": "3",        # replenish when To-Do holds fewer than N cards (0 = off)
    "aging_warn_days": "3",    # aging pill turns Bright Gold
    "aging_bad_days": "5",     # aging pill turns Magenta
    "iteration_weeks": "2",
    "member_wip_limit": "3",   # per-person active-card ceiling (coordinator view)
}


def get_setting(s, key, default=None):
    row = s.get(Setting, key)
    if row is not None and row.value is not None:
        return row.value
    return DEFAULT_SETTINGS.get(key, default)


def get_int(s, key):
    try:
        return int(get_setting(s, key))
    except (TypeError, ValueError):
        return int(DEFAULT_SETTINGS.get(key, 0))


def set_setting(s, key, value):
    row = s.get(Setting, key)
    if row is None:
        s.add(Setting(key=key, value=str(value)))
    else:
        row.value = str(value)


def all_settings(s):
    return {k: get_setting(s, k) for k in DEFAULT_SETTINGS}


def is_flat(s):
    return get_setting(s, "flat_mode") == "1"


# --------------------------------------------------------------------------
# Permissions
# --------------------------------------------------------------------------
_ALL = {"admin", "product_owner", "developer", "viewer"}
_DEV = {"admin", "product_owner", "developer"}
_MGR = {"admin", "product_owner"}
PERMISSIONS = {
    "edit_card": _DEV, "move_card": _DEV, "comment": _DEV, "ceremony": _DEV,
    "create_card": _DEV,
    "rank_backlog": _MGR, "delete_card": _MGR, "override_wip": _MGR,
    "manage_iterations": _MGR, "import": _MGR, "view_overview": _MGR,
    "manage_columns": {"admin"}, "manage_settings": {"admin"},
    "manage_rules": {"admin"}, "manage_measures": _MGR,
}
# In flat mode these are open to every signed-in person (viewers included):
FLAT_OPEN = {"edit_card", "move_card", "comment", "ceremony", "create_card",
             "rank_backlog", "delete_card", "override_wip",
             "manage_iterations", "import"}


def can(s, user, action):
    if user is None:
        return False
    if is_flat(s) and action in FLAT_OPEN:
        return True
    return user.role in PERMISSIONS.get(action, set())


def permission_map(s, user):
    return {a: can(s, user, a) for a in PERMISSIONS}


# --------------------------------------------------------------------------
# Columns & WIP
# --------------------------------------------------------------------------
def ordered_columns(s):
    return s.query(Column).order_by(Column.position, Column.id).all()


def column_counts(s):
    rows = s.query(Card.column_id, func.count(Card.id)).group_by(Card.column_id).all()
    return {cid: n for cid, n in rows}


def columns_by_kind(s, kind):
    return [c for c in ordered_columns(s) if c.kind == kind]


def wip_state(col, count):
    """'none' | 'ok' | 'at_limit' | 'over'  -- drives the header colour."""
    if not col.wip_limit:
        return "none"
    if count > col.wip_limit:
        return "over"
    if count == col.wip_limit:
        return "at_limit"
    return "ok"


def log_event(s, card_id, user, event_type, from_col=None, to_col=None,
              detail="", rule_id=None, ts=None):
    ev = Event(
        card_id=card_id,
        user=(user.username if hasattr(user, "username") else (user or "system")),
        event_type=event_type,
        from_col_id=from_col.id if from_col else None,
        to_col_id=to_col.id if to_col else None,
        from_col=from_col.name if from_col else None,
        to_col=to_col.name if to_col else None,
        detail=detail or "", rule_id=rule_id, timestamp=ts or now(),
    )
    s.add(ev)
    return ev


def notify(s, message, card=None, level="info", user_id=None):
    s.add(Notification(user_id=user_id, message=message[:300],
                       card_id=card.id if card else None, level=level))


# ---- column administration (admin only; the API checks the permission) ----
def add_column(s, name, kind="active", wip_limit=None, wip_mode="hard", user=None):
    name = (name or "").strip()
    if not name:
        raise ValueError("Column name is required.")
    pos = (s.query(func.max(Column.position)).scalar() or 0) + 1
    # new columns slot in just before the Done column to keep Done last
    done = columns_by_kind(s, "done")
    if done and kind != "done":
        pos = done[0].position
        for c in ordered_columns(s):
            if c.position >= pos:
                c.position += 1
    col = Column(name=name, kind=kind, position=pos,
                 wip_limit=wip_limit or None, wip_mode=wip_mode)
    s.add(col)
    s.flush()
    log_event(s, None, user, "column", to_col=col, detail=f"Column '{name}' added")
    return col


def update_column(s, col, data, user=None):
    changes = []
    if "name" in data and data["name"].strip() and data["name"].strip() != col.name:
        changes.append(f"renamed '{col.name}' -> '{data['name'].strip()}'")
        col.name = data["name"].strip()
    if "kind" in data and data["kind"] != col.kind:
        if col.kind == "done" and len(columns_by_kind(s, "done")) <= 1:
            raise ValueError("The board needs at least one Done column.")
        col.kind = data["kind"]
        changes.append(f"kind -> {col.kind}")
    if "wip_limit" in data:
        lim = data["wip_limit"]
        lim = int(lim) if str(lim).strip() not in ("", "None", "null") else None
        if lim is not None and lim < 1:
            lim = None
        if lim != col.wip_limit:
            changes.append(f"work limit -> {lim or 'none'}")
        col.wip_limit = lim
    if "wip_mode" in data and data["wip_mode"] in ("hard", "soft"):
        col.wip_mode = data["wip_mode"]
    if changes:
        log_event(s, None, user, "column", to_col=col,
                  detail=f"Column '{col.name}': " + "; ".join(changes))
    return col


def reorder_columns(s, ordered_ids):
    cols = {c.id: c for c in ordered_columns(s)}
    pos = 0
    for cid in ordered_ids:
        if cid in cols:
            cols[cid].position = pos
            pos += 1
    for c in cols.values():
        if c.id not in ordered_ids:
            c.position = pos
            pos += 1


def delete_column(s, col, move_to_id=None, user=None):
    if col.kind == "done" and len(columns_by_kind(s, "done")) <= 1:
        raise ValueError("The board needs at least one Done column.")
    cards = list(col.cards)
    if cards:
        target = s.get(Column, move_to_id) if move_to_id else None
        if target is None or target.id == col.id:
            raise ValueError("Choose a column to move this column's cards into.")
        for card in cards:
            _apply_move(s, card, target, user, position=None, note="column deleted")
    log_event(s, None, user, "column", detail=f"Column '{col.name}' deleted")
    s.delete(col)


# --------------------------------------------------------------------------
# Rank helpers
# --------------------------------------------------------------------------
def _next_rank(s, col):
    top = s.query(func.max(Card.rank)).filter(Card.column_id == col.id).scalar()
    return (top or 0.0) + 1.0


def _rank_at(s, col, position, exclude_id=None):
    """Rank value that slots a card at `position` (0-based) in `col`."""
    q = s.query(Card).filter(Card.column_id == col.id)
    if exclude_id:
        q = q.filter(Card.id != exclude_id)
    others = q.order_by(Card.rank, Card.id).all()
    if position is None or position >= len(others):
        return (others[-1].rank + 1.0) if others else 1.0
    if position <= 0:
        return others[0].rank - 1.0
    return (others[position - 1].rank + others[position].rank) / 2.0


def set_rank_order(s, ordered_ids):
    """Stack-rank a list of card ids (drag-to-prioritise)."""
    for i, cid in enumerate(ordered_ids, start=1):
        card = s.get(Card, cid)
        if card:
            card.rank = float(i)


# --------------------------------------------------------------------------
# Definition of Done
# --------------------------------------------------------------------------
def apply_dod_templates(s, card):
    """Copy the global DoD plus any task-type template onto a new card."""
    tpls = s.query(DoDTemplate).filter(
        (DoDTemplate.task_type.is_(None)) | (DoDTemplate.task_type == card.task_type)
    ).order_by(DoDTemplate.id).all()
    existing = {d.text for d in card.dod_items}
    for t in tpls:
        for line in t.item_list():
            if line not in existing:
                card.dod_items.append(DoDItem(
                    text=line, source=t.task_type or "global"))
                existing.add(line)


def dod_progress(card):
    total = len(card.dod_items)
    done = sum(1 for d in card.dod_items if d.checked)
    return done, total


def dod_complete(card):
    done, total = dod_progress(card)
    return done == total


# --------------------------------------------------------------------------
# Cards
# --------------------------------------------------------------------------
def create_card(s, user, data, column=None):
    title = (data.get("title") or "").strip()
    if not title:
        raise ValueError("Title is required.")
    cols = ordered_columns(s)
    if column is None:
        col_id = data.get("column_id")
        column = s.get(Column, int(col_id)) if col_id else None
    if column is None:
        column = (columns_by_kind(s, "backlog") or cols)[0]

    priority = data.get("priority") or "medium"
    task_type = data.get("task_type") or "feature"
    cos = data.get("class_of_service") or "standard"
    size = data.get("size") or None
    if priority not in PRIORITIES:
        raise ValueError("Unknown priority.")
    if task_type not in TASK_TYPES:
        raise ValueError("Unknown task type.")
    if cos not in CLASSES_OF_SERVICE:
        raise ValueError("Unknown urgency.")
    if size and size not in SIZES:
        raise ValueError("Size must be one of XS, S, M, L, XL.")

    ts = now()
    card = Card(
        title=title, description=(data.get("description") or "").strip(),
        column_id=column.id, rank=_next_rank(s, column),
        priority=priority, task_type=task_type, class_of_service=cos, size=size,
        tags=",".join(_clean_tags(data.get("tags"))),
        assignee_id=_int_or_none(data.get("assignee_id")),
        epic_id=_int_or_none(data.get("epic_id")),
        iteration_id=_int_or_none(data.get("iteration_id")),
        due_date=_parse_date(data.get("due_date")),
        created_at=ts, column_entered_at=ts,
        created_by=user.id if user else None,
    )
    if column.kind in ("active", "review"):
        card.started_at = ts
    s.add(card)
    s.flush()
    apply_dod_templates(s, card)
    for sub in data.get("subtasks") or []:
        if str(sub).strip():
            card.subtasks.append(Subtask(title=str(sub).strip()))
    log_event(s, card.id, user, "create", to_col=column,
              detail=f"Created in {column.name}")
    return card


EDITABLE = ("title", "description", "priority", "task_type", "class_of_service",
            "size", "tags", "assignee_id", "epic_id", "iteration_id", "due_date")


def edit_card(s, card, user, data):
    changes = []
    for f in EDITABLE:
        if f not in data:
            continue
        new = data[f]
        if f == "title":
            new = (new or "").strip()
            if not new:
                raise ValueError("Title cannot be empty.")
        elif f == "priority" and new not in PRIORITIES:
            raise ValueError("Unknown priority.")
        elif f == "task_type" and new not in TASK_TYPES:
            raise ValueError("Unknown task type.")
        elif f == "class_of_service" and new not in CLASSES_OF_SERVICE:
            raise ValueError("Unknown urgency.")
        elif f == "size":
            new = new or None
            if new and new not in SIZES:
                raise ValueError("Size must be one of XS, S, M, L, XL.")
        elif f == "tags":
            new = ",".join(_clean_tags(new))
        elif f in ("assignee_id", "epic_id", "iteration_id"):
            new = _int_or_none(new)
        elif f == "due_date":
            new = _parse_date(new)
        old = getattr(card, f)
        if old != new:
            setattr(card, f, new)
            changes.append(f"{f.replace('_', ' ')}: {old or '-'} -> {new or '-'}")
    if changes:
        log_event(s, card.id, user, "edit", detail="; ".join(changes))
    return changes


def block_card(s, card, user, reason):
    card.blocked = True
    card.block_reason = (reason or "").strip() or "No reason given"
    log_event(s, card.id, user, "block", card.column, card.column,
              detail=card.block_reason)


def unblock_card(s, card, user):
    card.blocked = False
    card.block_reason = None
    log_event(s, card.id, user, "unblock", card.column, card.column,
              detail="Block cleared")


def card_is_blocked(card):
    return bool(card.blocked) or (card.column is not None and card.column.kind == "blocked")


def is_overdue(card):
    if not card.due_date or (card.column and card.column.kind == "done"):
        return False
    return card.due_date < date.today()


def aging_days(card, at=None):
    at = at or now()
    return max(0.0, (at - card.column_entered_at).total_seconds() / 86400.0)


def aging_level(s, card):
    if card.column and card.column.kind in ("backlog", "done"):
        return "ok"
    d = aging_days(card)
    if d > get_int(s, "aging_bad_days"):
        return "bad"
    if d > get_int(s, "aging_warn_days"):
        return "warn"
    return "ok"


def card_to_dict(s, card, comment_counts=None):
    sub_done = sum(1 for x in card.subtasks if x.done)
    dod_done, dod_total = dod_progress(card)
    a = card.assignee
    return {
        "id": card.id, "key": card.key, "title": card.title,
        "description": card.description or "",
        "column_id": card.column_id,
        "column_kind": card.column.kind if card.column else None,
        "rank": card.rank, "priority": card.priority,
        "task_type": card.task_type, "class_of_service": card.class_of_service,
        "size": card.size, "tags": card.tag_list,
        "assignee": {"id": a.id, "name": a.display_name, "initials": a.initials} if a else None,
        "epic": {"id": card.epic.id, "name": card.epic.name} if card.epic else None,
        "iteration": ({"id": card.iteration.id, "name": card.iteration.name}
                      if card.iteration else None),
        "due_date": card.due_date.isoformat() if card.due_date else None,
        "overdue": is_overdue(card),
        "created_at": card.created_at.isoformat(),
        "column_entered_at": card.column_entered_at.isoformat(),
        "completed_at": card.completed_at.isoformat() if card.completed_at else None,
        "aging_days": round(aging_days(card), 1),
        "aging_level": aging_level(s, card),
        "subtasks_done": sub_done, "subtasks_total": len(card.subtasks),
        "dod_done": dod_done, "dod_total": dod_total,
        "blocked": card_is_blocked(card),
        "block_reason": card.block_reason,
        "stale": bool(card.stale),
        "rollover_count": card.rollover_count,
        "comments": (comment_counts or {}).get(card.id, 0),
    }


def _clean_tags(raw):
    if isinstance(raw, str):
        raw = raw.split(",")
    out = []
    for t in raw or []:
        t = str(t).strip().lstrip("#")
        if t and t.lower() not in [x.lower() for x in out]:
            out.append(t)
    return out[:8]


def _int_or_none(v):
    try:
        return int(v) if v not in (None, "", "null", "None") else None
    except (TypeError, ValueError):
        return None


def _parse_date(v):
    if not v:
        return None
    if isinstance(v, date):
        return v
    try:
        return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"Bad date '{v}', expected YYYY-MM-DD.")


# --------------------------------------------------------------------------
# Moving cards (pull system)
# --------------------------------------------------------------------------
def check_pull(s, card, to_col, user, override_reason=None):
    """Decide whether `card` may be pulled into `to_col`.

    Returns a dict: ok, code, error, violation, override.
      * Done gate     -- DoD must be 100 % checked
      * Soft limit    -- allowed, but logged as a violation and warned about
      * Hard limit    -- refused unless a manager logs an override reason
    """
    res = {"ok": True, "code": None, "error": None,
           "violation": False, "override": False, "can_override": False}

    if to_col.kind == "done" and not dod_complete(card):
        done, total = dod_progress(card)
        res.update(ok=False, code="dod_incomplete",
                   error=f"The checklist is {done}/{total} complete. "
                         "Check every item before moving the card to Done.")
        return res

    if to_col.wip_limit and card.column_id != to_col.id:
        count = s.query(func.count(Card.id)).filter(Card.column_id == to_col.id).scalar()
        if count >= to_col.wip_limit:           # this pull would exceed the limit
            res["violation"] = True
            if to_col.wip_mode == "soft":
                return res                       # allowed; caller logs + warns
            res["can_override"] = can(s, user, "override_wip")
            reason = (override_reason or "").strip()
            if reason and res["can_override"]:
                if len(reason) < 3:
                    res.update(ok=False, code="override_reason",
                               error="Give a real reason for the override.")
                    return res
                res["override"] = True
                return res
            res.update(ok=False, code="wip_blocked",
                       error=f"'{to_col.name}' is at its work limit "
                             f"({count}/{to_col.wip_limit}). "
                             + ("A manager override with a logged reason is required."
                                if res["can_override"] else
                                "Finish something first, or ask a Product Owner/Admin to override."))
    return res


def _apply_move(s, card, to_col, user, position=None, note="", reason=None,
                violation=False, override=False):
    """The actual state change. Assumes check_pull already approved it."""
    ts = now()
    frm = card.column
    same = frm is not None and frm.id == to_col.id

    if same:
        if position is not None:
            card.rank = _rank_at(s, to_col, position, exclude_id=card.id)
        return

    # leaving a Blocked column clears the flag; entering one raises it
    if frm.kind == "blocked" and to_col.kind != "blocked":
        card.blocked = False
        card.block_reason = None
    if to_col.kind == "blocked":
        card.blocked = True
        card.block_reason = reason or card.block_reason or "Moved to Blocked"

    card.column_id = to_col.id
    card.column = to_col
    card.column_entered_at = ts
    card.rank = _rank_at(s, to_col, position, exclude_id=card.id)
    card.stale = False                       # new column, fresh start

    if to_col.kind in ("active", "review") and card.started_at is None:
        card.started_at = ts
    if to_col.kind == "done":
        card.completed_at = ts
        if card.started_at is None:
            card.started_at = ts
    elif frm.kind == "done":
        card.completed_at = None             # re-opened

    # auto-attach to the running iteration when work is committed
    if to_col.kind == "ready" and card.iteration_id is None:
        active = s.query(Iteration).filter_by(status="active").first()
        if active:
            card.iteration_id = active.id

    detail = note or f"{frm.name} -> {to_col.name}"
    log_event(s, card.id, user, "move", frm, to_col, detail=detail, ts=ts)
    s.flush()

    if override:
        log_event(s, card.id, user, "override", frm, to_col,
                  detail=f"Manager override of {to_col.name} work limit: {reason}", ts=ts)
    if violation:
        log_event(s, card.id, user, "violation", frm, to_col,
                  detail=f"{to_col.name} exceeded work limit ({to_col.wip_limit})", ts=ts)

    _resolve_corrections(s, frm, user, card)


def _resolve_corrections(s, src_col, user, card):
    """If `src_col` was over its limit and is now back within it, close the
    open violations and log a 'correction' (Measure 2: self-correction)."""
    if not src_col.wip_limit:
        return
    count = s.query(func.count(Card.id)).filter(Card.column_id == src_col.id).scalar()
    if count > src_col.wip_limit:
        return
    open_v = s.query(Event).filter(
        Event.event_type == "violation", Event.to_col_id == src_col.id,
        Event.resolved_at.is_(None)).all()
    if open_v:
        ts = now()
        for ev in open_v:
            ev.resolved_at = ts
        log_event(s, card.id, user, "correction", src_col, src_col,
                  detail=f"{src_col.name} is back within its work limit", ts=ts)


def move_card(s, card, to_col, user, position=None, override_reason=None):
    """Pull a card. Returns a result dict the API can hand straight to the UI."""
    before_trigger = order_point_status(s)["triggered"]
    if not can(s, user, "move_card"):
        return {"ok": False, "code": "forbidden",
                "error": "Your role is read-only on this board."}

    if card.column_id == to_col.id:                    # re-rank inside a column
        _apply_move(s, card, to_col, user, position=position)
        return {"ok": True, "moved": False, "warning": None,
                "planning_trigger": False}

    chk = check_pull(s, card, to_col, user, override_reason)
    if not chk["ok"]:
        return chk

    from_col = card.column
    reason = (override_reason or "").strip() or None
    _apply_move(s, card, to_col, user, position=position, reason=reason,
                violation=chk["violation"], override=chk["override"])
    s.flush()

    warning = None
    count = s.query(func.count(Card.id)).filter(Card.column_id == to_col.id).scalar()
    if chk["violation"]:
        warning = (f"work limit exceeded: {to_col.name} now holds {count} cards "
                   f"(limit {to_col.wip_limit}).")
        notify(s, f"{card.key} pushed {to_col.name} over its work limit "
                  f"({count}/{to_col.wip_limit}).", card, "critical")
    elif to_col.wip_limit and count == to_col.wip_limit:
        warning = f"{to_col.name} is now at its work limit ({count}/{to_col.wip_limit})."

    run_rules(s, "moved_to_column", card=card, user=user)
    if to_col.wip_limit and count >= to_col.wip_limit:
        run_rules(s, "wip_at_limit", card=card, user=user, column=to_col)

    after = order_point_status(s)
    return {"ok": True, "moved": True, "warning": warning,
            "violation": chk["violation"], "override": chk["override"],
            "planning_trigger": bool(after["triggered"] and not before_trigger),
            "from": from_col.name, "to": to_col.name}


# --------------------------------------------------------------------------
# On-demand planning (order point)
# --------------------------------------------------------------------------
def order_point_status(s):
    threshold = get_int(s, "order_point")
    ready = columns_by_kind(s, "ready")
    ready_ids = [c.id for c in ready]
    count = (s.query(func.count(Card.id)).filter(Card.column_id.in_(ready_ids)).scalar()
             if ready_ids else 0)
    backlog_ids = [c.id for c in columns_by_kind(s, "backlog")]
    available = (s.query(func.count(Card.id)).filter(Card.column_id.in_(backlog_ids)).scalar()
                 if backlog_ids else 0)
    return {
        "enabled": threshold > 0 and bool(ready),
        "threshold": threshold, "ready_count": count,
        "triggered": threshold > 0 and bool(ready) and count < threshold,
        "backlog_available": available,
        "ready_column": ready[0].name if ready else None,
        "ready_column_id": ready[0].id if ready else None,
    }


# --------------------------------------------------------------------------
# Iterations
# --------------------------------------------------------------------------
def validate_iteration(start, end):
    if end < start:
        raise ValueError("End date must be after the start date.")
    days = (end - start).days + 1
    if days < 7 or days > 28:
        raise ValueError("An iteration timebox must be between 1 and 4 weeks (7-28 days).")


def create_iteration(s, name, goal, start, end):
    validate_iteration(start, end)
    it = Iteration(name=name.strip() or "Iteration", goal=goal or "",
                   start_date=start, end_date=end, status="planned")
    s.add(it)
    s.flush()
    return it


def start_iteration(s, it, user=None):
    if s.query(Iteration).filter(Iteration.status == "active", Iteration.id != it.id).first():
        raise ValueError("Another iteration is already active. Close it first.")
    it.status = "active"


def close_iteration(s, it, user=None, next_id=None):
    """Close an iteration; unfinished cards roll over automatically."""
    nxt = s.get(Iteration, next_id) if next_id else None
    leftovers = [c for c in s.query(Card).filter(Card.iteration_id == it.id).all()
                 if c.column.kind != "done"]
    if nxt is None and leftovers:
        length = (it.end_date - it.start_date).days + 1
        start = it.end_date + timedelta(days=1)
        nxt = create_iteration(s, f"{it.name} (next)", "", start,
                               start + timedelta(days=length - 1))
    for c in leftovers:
        c.iteration_id = nxt.id
        c.rollover_count += 1
        log_event(s, c.id, user, "rollover",
                  detail=f"Rolled over from '{it.name}' to '{nxt.name}'")
    it.status = "closed"
    it.closed_at = now()
    return {"rolled": len(leftovers), "next": nxt}


def iteration_summary(s, it):
    cards = s.query(Card).filter(Card.iteration_id == it.id).all()
    done = [c for c in cards if c.column.kind == "done"]
    total = len(cards)
    days_total = (it.end_date - it.start_date).days + 1
    elapsed = min(max((date.today() - it.start_date).days + 1, 0), days_total)
    return {
        "id": it.id, "name": it.name, "goal": it.goal or "",
        "start_date": it.start_date.isoformat(), "end_date": it.end_date.isoformat(),
        "status": it.status, "weeks": it.weeks,
        "total": total, "done": len(done),
        "pct": round(len(done) / total * 100) if total else 0,
        "days_total": days_total, "days_elapsed": elapsed,
        "days_left": max(days_total - elapsed, 0),
    }


# --------------------------------------------------------------------------
# Cycle time / lead time / flow
# --------------------------------------------------------------------------
def percentile(values, p):
    """Linear-interpolated percentile (p in 0..100)."""
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return None
    if len(vals) == 1:
        return vals[0]
    k = (len(vals) - 1) * p / 100.0
    lo, hi = int(k), min(int(k) + 1, len(vals) - 1)
    return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)


def completed_cards(s, since=None):
    """Finished cards with cycle time (start -> done) and lead time
    (creation -> done), both in days."""
    q = s.query(Card).filter(Card.completed_at.isnot(None))
    if since:
        q = q.filter(Card.completed_at >= since)
    out = []
    for c in q.order_by(Card.completed_at).all():
        start = c.started_at or c.created_at
        out.append({
            "card": c, "id": c.id, "key": c.key, "title": c.title,
            "completed_at": c.completed_at, "created_at": c.created_at,
            "cycle_days": max((c.completed_at - start).total_seconds() / 86400.0, 0.0),
            "lead_days": max((c.completed_at - c.created_at).total_seconds() / 86400.0, 0.0),
            "task_type": c.task_type,
        })
    return out


def column_segments(s):
    """Every stay a card made in a column, rebuilt from the event log.
    Returns list of dicts {card_id, col_id, start, end (None if still there)}."""
    live = {cid for (cid,) in s.query(Card.id).all()}
    evs = (s.query(Event).filter(Event.event_type.in_(("create", "move")),
                                 Event.card_id.isnot(None), Event.to_col_id.isnot(None))
           .order_by(Event.card_id, Event.timestamp, Event.id).all())
    by_card = defaultdict(list)
    for e in evs:
        if e.card_id in live:
            by_card[e.card_id].append(e)
    segs = []
    for cid, lst in by_card.items():
        for i, e in enumerate(lst):
            end = lst[i + 1].timestamp if i + 1 < len(lst) else None
            segs.append({"card_id": cid, "col_id": e.to_col_id,
                         "start": e.timestamp, "end": end})
    return segs


def dwell_stats(s, segs=None):
    """Average days a card spends in each column (finished stays only) plus
    the sample count; used for the 'average time per column' chart and as the
    historical benchmark on the aging chart."""
    segs = segs if segs is not None else column_segments(s)
    acc = defaultdict(list)
    for g in segs:
        if g["end"]:
            acc[g["col_id"]].append((g["end"] - g["start"]).total_seconds() / 86400.0)
    return {cid: {"avg": sum(v) / len(v), "n": len(v),
                  "p85": percentile(v, 85)} for cid, v in acc.items()}


def flow_efficiency(s, cards=None, segs=None):
    """Touch time / lead time for finished cards, as a percentage.
    Touch time = days spent in active + review columns."""
    cards = cards if cards is not None else completed_cards(s)
    if not cards:
        return None
    segs = segs if segs is not None else column_segments(s)
    kinds = {c.id: c.kind for c in ordered_columns(s)}
    touch = defaultdict(float)
    for g in segs:
        if g["end"] and kinds.get(g["col_id"]) in ("active", "review"):
            touch[g["card_id"]] += (g["end"] - g["start"]).total_seconds() / 86400.0
    t = sum(min(touch.get(c["id"], 0.0), c["lead_days"]) for c in cards)
    lead = sum(c["lead_days"] for c in cards)
    return round(t / lead * 100, 1) if lead else None


def wip_utilisation(s):
    """Cards in WIP-limited columns divided by the sum of those limits."""
    counts = column_counts(s)
    limited = [c for c in ordered_columns(s) if c.wip_limit]
    cap = sum(c.wip_limit for c in limited)
    used = sum(counts.get(c.id, 0) for c in limited)
    return round(used / cap * 100, 1) if cap else None, used, cap


# --------------------------------------------------------------------------
# Automation rules  (if-this-then-that)
# --------------------------------------------------------------------------
TRIGGERS = {
    "aging_over": "A card stays in a column for more than N days",
    "all_subtasks_done": "Every subtask of a card is checked",
    "moved_to_column": "A card is moved into a column",
    "wip_at_limit": "A column reaches its work limit",
    "due_within": "A card is due within N days",
}
ACTIONS = {
    "flag_stale": "Mark the card as Not updated",
    "notify": "Send a message to the team",
    "add_tag": "Add a tag to the card",
    "set_priority": "Set the card's priority",
}
_last_sweep = {"t": None}


def _fmt(msg, card, column=None, days=None):
    return (msg or "").format(
        key=card.key if card else "", title=card.title if card else "",
        column=(column.name if column else (card.column.name if card and card.column else "")),
        days=days if days is not None else "")


def _already_fired(s, rule, card):
    since = card.column_entered_at
    return s.query(Event.id).filter(
        Event.rule_id == rule.id, Event.card_id == card.id,
        Event.timestamp >= since).first() is not None


def _fire(s, rule, card, user=None, column=None, days=None):
    act, val = rule.action, rule.action_value or ""
    detail = f"Rule '{rule.name}': "
    if act == "flag_stale":
        card.stale = True
        detail += "marked as not updated"
        notify(s, f"{card.key} marked as not updated -- {card.title}", card, "warning")
    elif act == "notify":
        msg = _fmt(val or "{key} needs attention: {title}", card, column, days)
        notify(s, msg, card, "info")
        detail += f"notified ('{msg}')"
    elif act == "add_tag":
        tags = card.tag_list
        if val and val.lower() not in [t.lower() for t in tags]:
            card.tags = ",".join(tags + [val])
        detail += f"tag '{val}' added"
    elif act == "set_priority":
        if val in PRIORITIES:
            card.priority = val
        detail += f"priority set to {val}"
    rule.fired_count += 1
    log_event(s, card.id, "automation", "automation", detail=detail, rule_id=rule.id)


def run_rules(s, trigger, card=None, user=None, column=None):
    """Event-driven evaluation (a card moved, a subtask was ticked ...)."""
    if card is None:
        return
    rules = s.query(AutomationRule).filter_by(trigger=trigger, enabled=True).all()
    for r in rules:
        ok = False
        if trigger == "moved_to_column":
            ok = str(r.column_id or "") == str(card.column_id)
        elif trigger == "all_subtasks_done":
            ok = (len(card.subtasks) > 0 and all(x.done for x in card.subtasks)
                  and card.column.kind != "done")
        elif trigger == "wip_at_limit":
            ok = (r.column_id in (None, "") or str(r.column_id) == str(column.id if column else ""))
        if ok and not _already_fired(s, r, card):
            _fire(s, r, card, user, column=column)


def sweep_time_rules(s, force=False):
    """Time-based rules (aging, due date). Cheap enough to run whenever the
    board loads; throttled to once a minute."""
    t = _last_sweep["t"]
    if not force and t and (datetime.now() - t).total_seconds() < 60:
        return 0
    _last_sweep["t"] = datetime.now()
    fired = 0
    rules = s.query(AutomationRule).filter(
        AutomationRule.enabled.is_(True),
        AutomationRule.trigger.in_(("aging_over", "due_within"))).all()
    if not rules:
        return 0
    cards = s.query(Card).all()
    for r in rules:
        try:
            n = float(r.trigger_value or 0)
        except ValueError:
            continue
        for c in cards:
            kind = c.column.kind
            if kind == "done":
                continue
            if r.trigger == "aging_over":
                if r.column_id:
                    if str(r.column_id) != str(c.column_id):
                        continue
                elif kind in ("backlog", "ready"):
                    continue
                d = aging_days(c)
                if d > n and not _already_fired(s, r, c):
                    _fire(s, r, c, days=int(d))
                    fired += 1
            elif r.trigger == "due_within" and c.due_date:
                if (c.due_date - date.today()).days <= n and not _already_fired(s, r, c):
                    _fire(s, r, c, days=n)
                    fired += 1
    return fired


# --------------------------------------------------------------------------
# Coordinator overview
# --------------------------------------------------------------------------
def team_overview(s):
    cols = ordered_columns(s)
    counts = column_counts(s)
    limit = get_int(s, "member_wip_limit")
    stale_days = get_int(s, "aging_bad_days")
    cards = s.query(Card).all()
    stalled = []
    for c in cards:
        if c.column.kind in ("backlog", "done"):
            continue
        d = aging_days(c)
        if c.stale or d > stale_days:
            stalled.append({
                "id": c.id, "key": c.key, "title": c.title, "col": c.column.name,
                "owner": c.assignee.display_name if c.assignee else "Unassigned",
                "blocked": card_is_blocked(c), "idle_days": round(d, 1)})
    stalled.sort(key=lambda r: r["idle_days"], reverse=True)

    load = defaultdict(int)
    for c in cards:
        if c.assignee_id and c.column.kind in ("active", "review", "blocked"):
            load[c.assignee_id] += 1
    users = {u.id: u for u in s.query(User).all()}
    over = [{"owner": users[uid].display_name, "active": n, "over_by": n - limit}
            for uid, n in load.items() if n > limit]
    over.sort(key=lambda r: r["active"], reverse=True)
    workload = [{"owner": users[uid].display_name, "active": n,
                 "limit": limit} for uid, n in sorted(load.items(), key=lambda x: -x[1])]

    done_ids = {c.id for c in cols if c.kind == "done"}
    total = len(cards)
    done = sum(counts.get(i, 0) for i in done_ids)
    return {
        "stalled": stalled, "overcommitted": over, "workload": workload,
        "member_limit": limit, "stale_days": stale_days,
        "total": total, "done": done,
        "done_pct": round(done / total * 100) if total else 0,
        "blocked": sum(1 for c in cards if card_is_blocked(c)),
        "overdue": sum(1 for c in cards if is_overdue(c)),
        "unassigned": sum(1 for c in cards
                          if not c.assignee_id and c.column.kind != "done"),
    }

"""seed_data.py -- loads the real project: the 92 Scrumban cards of Sprints 1-5.

The cards come from project_cards.py (copied from Scrumban_tasks_Sprint1-5.xlsx).
Card 1 is SB-01 on the board, and so on up to SB-92.

How the cards are placed so that every part of the board has something to show:
  Sprints 1-4   closed, every card Done with back-dated history (charts, burnup, cycle time)
  Sprint 5      active (adoption period and final wrap up, 28 cards): Ready, In Progress (at its
                limit), In Review (over its limit after a manager override), Blocked, Done, and
                the final wrap-up cards (SB-81 to SB-92) still waiting in the Backlog

Run ``python seed_data.py --reset`` to wipe the database and start over.
"""
import os
import random
import sys
from datetime import date, datetime, timedelta

from werkzeug.security import generate_password_hash

import models
from models import (
    AutomationRule, Baseline, Card, Column, Comment, DoDItem, DoDTemplate,
    Epic, Event, Issue, Iteration, Login, Notification, RetroItem,
    RetroSession, Setting, Subtask, Team, User, now,
)
import scrumban_engine as eng
from project_cards import CARDS, EPICS, STUDENT_USER

RNG = random.Random(2026)

USERS = [
    # (username, display name, role, password)
    # Each password can be replaced with an environment variable (for example
    # PW_DANIEL) so real passwords do not have to be kept in this file.
    ("daniel", "Daniel De Varona - Team Leader/Documentation", "admin",
     os.environ.get("PW_DANIEL") or "daniel1234"),
    ("masoud", "Masoud Sadjadi - Product Owner", "product_owner",
     os.environ.get("PW_MASOUD") or "masoud1234"),
    ("raul", "Raul Alvarenga - Developer & Designer/Scrum Master", "admin",
     os.environ.get("PW_RAUL") or "raul1985"),
    ("christopher", "Christopher Cifuentes - Developer/QA Tester", "admin",
     os.environ.get("PW_CHRISTOPHER") or "christopher1234"),
    ("cristian", "Cristian Vargas - Developer/Compliance", "admin",
     os.environ.get("PW_CRISTIAN") or "cristian1234"),
    ("viewer", "Viewer - Read only", "viewer",
     os.environ.get("PW_VIEWER") or "viewer1234"),
    # test accounts used to show the Developer and Viewer roles in the demo
    ("testdev", "Test Developer", "developer",
     os.environ.get("PW_TESTDEV") or "developer1234"),
    ("testview", "Test Viewer", "viewer",
     os.environ.get("PW_TESTVIEW") or "testview1234"),
]
EXTRA_ACCOUNTS = ("testdev", "testview")
TEAM = [u[0] for u in USERS if u[0] not in ("masoud", "viewer", "testdev", "testview")]     # the people who do the work

# (key, name, kind, wip_limit, wip_mode)
COLUMNS = [
    ("backlog", "Backlog", "backlog", None, "soft"),
    ("ready", "Ready to Start", "ready", None, "soft"),
    ("progress", "In Progress", "active", 4, "hard"),
    ("review", "In Review", "review", 2, "hard"),
    ("blocked", "Blocked", "blocked", None, "soft"),
    ("done", "Done", "done", None, "soft"),
]

SPRINT_GOALS = {
    1: "Prove the idea with a small working slice: move one card on the real server and log one anonymous event.",
    2: "Add work limits, the self correction option and the staleness indicator.",
    3: "Add the roster, blocking, comments, the personal My Work view and the weekly measures export.",
    4: "Give the coordinator team health views and start the two week adoption period with two volunteer teams.",
    5: "Keep the board stable during the adoption period, get the final measures ready for the sponsor review and wrap up the project: final version online, last checks and the closing retrospective.",
}

# Sprint 5 cards that are already moving: card number -> (column, days in that column,
# due in days, block reason).  Card numbers not listed here and in Sprint 5 are Done (70, 80)
# or still in the Backlog (75, 76, 79).
S5_LIVE = {
    65: ("progress", 4.5, None, None),
    68: ("progress", 1.2, 5, None),
    69: ("progress", 0.8, 1, None),
    73: ("progress", 2.0, None, None),
    66: ("review", 1.8, None, None),
    71: ("review", 0.6, 3, None),
    78: ("review", 2.6, None, None),
    67: ("blocked", 6.3, None,
         "The volunteer teams are still logging events, so the export would miss the last days"),
    72: ("blocked", 3.2, 4,
         "Waiting for the sponsor to confirm the date of the review"),
    74: ("ready", 2.2, None, None),
    77: ("ready", 1.4, None, None),
}
S5_DONE = {70: 3.0, 80: 1.5}                 # card number -> days ago it was finished
S5_BACKLOG = {75: 14, 76: 12, 79: 9}         # card number -> days ago it was created
S5_LATE_DUE = {82: 6, 89: 7}    # final wrap-up cards that have a deadline: card number -> due in days

# Done-sprint timing: average days a card spends in progress shrinks from sprint to
# sprint (this is what "lag reduction" in Measure 3 is about).
ACT_DAYS = {1: 3.0, 2: 2.6, 3: 2.2, 4: 1.8}


def _at(days_ago, jitter_hours=True):
    t = now() - timedelta(days=days_ago)
    if jitter_hours and days_ago >= 1:
        t = t.replace(hour=RNG.randint(9, 17), minute=RNG.randint(0, 59), second=0)
    return t


def _emit_path(s, card, steps, cols, who="christopher"):
    """Write create/move events for a list of (column_key, timestamp) steps and
    set the card's current column + timing fields from the last step."""
    prev = None
    for key, ts in steps:
        col = cols[key]
        if prev is None:
            eng.log_event(s, card.id, who, "create", to_col=col,
                          detail=f"Created in {col.name}", ts=ts)
        else:
            eng.log_event(s, card.id, who, "move", cols[prev], col,
                          detail=f"{cols[prev].name} -> {col.name}", ts=ts)
        if col.kind in ("active", "review") and card.started_at is None:
            card.started_at = ts
        prev = key
    last_key, last_ts = steps[-1]
    last_col = cols[last_key]
    card.column_id = last_col.id
    card.column_entered_at = last_ts
    card.created_at = steps[0][1]
    if last_col.kind == "done":
        card.completed_at = last_ts
    if last_col.kind == "blocked":
        card.blocked = True


def seed_all(s):
    team = Team(name="FIU Scrumban Board Team")
    s.add(team)
    s.flush()

    users = {}
    for uname, display, role, pw in USERS:
        u = User(username=uname, password_hash=generate_password_hash(pw),
                 display_name=display, team_id=team.id, role=role)
        s.add(u)
        users[uname] = u
    s.flush()

    cols = {}
    for pos, (key, name, kind, lim, mode) in enumerate(COLUMNS):
        c = Column(name=name, kind=kind, position=pos, wip_limit=lim, wip_mode=mode)
        s.add(c)
        cols[key] = c
    epics = []
    for name in EPICS:
        e = Epic(name=name)
        s.add(e)
        epics.append(e)
    s.flush()

    for k, v in eng.DEFAULT_SETTINGS.items():
        eng.set_setting(s, k, v)

    # ---- Done checklists ----
    s.add_all([
        DoDTemplate(name="Checklist for every card", task_type=None, items="\n".join([
            "Product Owner confirmed the task is complete",
            "Another team member reviewed the work",
            "Tests pass",
            "Documentation updated"])),
        DoDTemplate(name="Checklist for bug fixes", task_type="bug", items="\n".join([
            "Cause of the problem written down",
            "Test added so it does not happen again"])),
        DoDTemplate(name="Checklist for new features", task_type="feature",
                    items="Checked that people with disabilities can use it"),
    ])
    s.flush()

    # ---- sprints 1-5 (Sprint 5 is the active one) ----
    today = date.today()
    s5_start = today - timedelta(days=6)
    its = {}
    for n in range(1, 6):
        start = s5_start + timedelta(days=14 * (n - 5))
        status = "closed" if n < 5 else "active"
        it = Iteration(name=f"Sprint {n}", goal=SPRINT_GOALS[n], start_date=start,
                       end_date=start + timedelta(days=13), status=status)
        if status == "closed":
            it.closed_at = datetime(start.year, start.month, start.day, 17, 0) + timedelta(days=13)
        s.add(it)
        its[n] = it
    s.flush()

    def mk_card(n, sprint, student, title, desc, typ, pri, ep, cos, size, tags):
        c = Card(id=n, title=title, description=desc, task_type=typ, priority=pri,
                 epic_id=epics[ep].id, assignee_id=users[STUDENT_USER[student]].id,
                 class_of_service=cos, size=size, tags=tags, rank=0,
                 column_id=cols["backlog"].id, iteration_id=its[sprint].id,
                 created_by=users["masoud"].id)
        s.add(c)
        s.flush()
        return c

    by_n = {}
    ranks = {k: 0 for k in cols}
    for (n, sprint, student, title, desc, typ, pri, ep, cos, size, tags) in CARDS:
        who = STUDENT_USER[student]
        card = mk_card(n, sprint, student, title, desc, typ, pri, ep, cos, size, tags)
        by_n[n] = card
        pos_in_sprint = (n - 1) % 16            # 0..15 inside its sprint

        if sprint <= 4 or n in S5_DONE:
            # ---------- finished cards with a full back-dated history ----------
            if sprint <= 4:
                start = its[sprint].start_date
                day = 3.5 + pos_in_sprint * (9.5 / 15.0) + RNG.uniform(-0.8, 0.8)
                t_done = datetime(start.year, start.month, start.day) + timedelta(days=day)
                t_done = t_done.replace(hour=RNG.randint(9, 17), minute=RNG.randint(0, 59))
                f = ACT_DAYS[sprint]
            else:
                t_done = _at(S5_DONE[n])
                f = 1.6
            act = max(0.4, f * RNG.uniform(0.5, 1.5))
            rev = 0.0 if typ == "research" else max(0.2, f * 0.45 * RNG.uniform(0.5, 1.5))
            blk = RNG.uniform(0.8, 1.8) if RNG.random() < 0.12 else 0.0
            rd = RNG.uniform(0.5, 2.5)
            bl = RNG.uniform(2.0, 6.0)
            t_rev = t_done - timedelta(days=rev)
            t_act = t_rev - timedelta(days=act + blk)
            t_ready = t_act - timedelta(days=rd)
            t_created = t_ready - timedelta(days=bl)
            steps = [("backlog", t_created), ("ready", t_ready), ("progress", t_act)]
            if blk:
                half = timedelta(days=act / 2.0)
                steps += [("blocked", t_act + half), ("progress", t_act + half + timedelta(days=blk))]
            if rev:
                steps.append(("review", t_rev))
            steps.append(("done", t_done))
            _emit_path(s, card, steps, cols, who)
            if cos == "fixed_date":
                card.due_date = (t_done + timedelta(days=1)).date()
            eng.apply_dod_templates(s, card)
            for d in card.dod_items:
                d.checked = True
            if typ == "feature" and act > 2.0:
                for t in ("Design", "Implement", "Write tests"):
                    card.subtasks.append(Subtask(title=t, done=True))

        elif n in S5_LIVE:
            # ---------- Sprint 5 cards that are moving right now ----------
            colkey, age, due_in, reason = S5_LIVE[n]
            card.block_reason = reason
            if due_in is not None:
                card.due_date = today + timedelta(days=due_in)
            ranks[colkey] += 1
            card.rank = float(ranks[colkey])
            t_here = now() - timedelta(days=age)
            if colkey == "ready":
                steps = [("ready", t_here)]
                t_ready = t_here
            else:
                dwell = {"review": RNG.uniform(1.5, 3.0), "blocked": RNG.uniform(1.5, 3.0),
                         "progress": 0.0}[colkey]
                t_prog = t_here - timedelta(days=dwell)
                t_ready = t_prog - timedelta(days=RNG.uniform(1.0, 3.0))
                steps = [("ready", t_ready), ("progress", t_prog if colkey != "progress" else t_here)]
                if colkey in ("review", "blocked"):
                    steps.append((colkey, t_here))
            steps.insert(0, ("backlog", t_ready - timedelta(days=RNG.uniform(3, 10))))
            _emit_path(s, card, steps, cols, who)
            if card.blocked:
                eng.log_event(s, card.id, who, "block", cols["blocked"], cols["blocked"],
                              detail=reason, ts=card.column_entered_at)
            eng.apply_dod_templates(s, card)

        else:
            # ---------- still waiting in the Backlog (rest of Sprint 5, including the final wrap-up cards SB-81 to SB-92) ----------
            ranks["backlog"] += 1
            card.rank = float(ranks["backlog"])
            age = S5_BACKLOG.get(n, 3 + (n % 5))
            if n in S5_LATE_DUE:
                card.due_date = today + timedelta(days=S5_LATE_DUE[n])
            _emit_path(s, card, [("backlog", _at(age))], cols, who)
            eng.apply_dod_templates(s, card)
    s.flush()

    # ---- partly finished checklists and subtasks on the Sprint 5 cards ----
    def tick(n, dod_checked, subs):
        c = by_n[n]
        for i, d in enumerate(c.dod_items):
            d.checked = i < dod_checked
        for t, done in subs:
            c.subtasks.append(Subtask(title=t, done=done))

    tick(65, 1, [("Check the server logs", True), ("Restart test", True), ("Write the daily note", False)])
    tick(68, 1, [("Write the deployment steps", True), ("Run from a clean setup", False), ("Check the settings", False)])
    tick(69, 2, [("Reproduce the bug on a phone", True), ("Fix the layout", False), ("Test in two browsers", False)])
    tick(73, 1, [("Run the core flows", True), ("Run the coordinator checks", False)])
    tick(66, 4, [("Find the cause", True), ("Patch", True), ("Add a regression test", True)])
    tick(71, 3, [("Practice the board flow", True), ("Practice My Work", True), ("Practice the coordinator page", False)])
    tick(78, 5, [("Count the logins", True), ("Compare with a manual count", True)])
    tick(67, 0, [("Check the script on test data", True), ("Run on the real logs", False)])
    tick(72, 0, [("Prepare the staging link", True), ("Confirm the date", False)])
    tick(74, 0, [("List the open bugs", False)])
    tick(77, 0, [])
    s.flush()

    # ---- a manager override that pushed In Review over its limit ----
    demo = by_n[71]
    eng.log_event(s, demo.id, "masoud", "override", cols["progress"], cols["review"],
                  detail="Manager override of the In Review work limit: the sponsor review is this week "
                         "and the demo practice has to be checked", ts=demo.column_entered_at)
    eng.log_event(s, demo.id, "masoud", "violation", cols["progress"], cols["review"],
                  detail="In Review exceeded work limit (2)", ts=demo.column_entered_at)

    # ---- historical work limit breaks + corrections (Measure 2) ----
    finished = s.query(Card).filter(Card.completed_at.isnot(None)).all()
    for days_ago, minutes in ((40, 3), (36, 2), (33, 4), (29, 1), (25, 22),
                              (21, 3), (17, 2), (13, 4), (9, 1), (5, 3)):
        ts = _at(days_ago)
        live = [c for c in finished if c.created_at <= ts <= c.completed_at]
        card = RNG.choice(live or finished)
        who = RNG.choice(TEAM)
        v = eng.log_event(s, card.id, who, "violation", cols["ready"], cols["progress"],
                          detail="In Progress exceeded work limit (4)", ts=ts)
        v.resolved_at = ts + timedelta(minutes=minutes)
        eng.log_event(s, card.id, who, "correction", cols["progress"], cols["progress"],
                      detail="In Progress is back within its work limit", ts=v.resolved_at)

    # ---- comments ----
    def say(n, who, body, hours_ago):
        s.add(Comment(card_id=by_n[n].id, user_id=users[who].id, body=body,
                      timestamp=now() - timedelta(hours=hours_ago)))
    say(67, "cristian", "The volunteer teams are still logging events. I will run the export when the adoption period ends.", 60)
    say(67, "masoud", "Agreed. Keep it blocked until the logs are complete and tell me when it is done.", 44)
    say(72, "daniel", "I sent the proposed dates to the sponsor. Still waiting for an answer.", 30)
    say(72, "raul", "I will mention it in the next meeting with the Product Owner.", 20)
    say(66, "christopher", "I tested the fix with a card that has no assignee. The export now finishes. Please take another look.", 12)
    say(69, "christopher", "The progress bar text is still cut off on a 320px phone screen. Please check it before moving to review.", 8)
    say(71, "raul", "The demo flow is good. Please also practice the My Work part.", 5)
    say(65, "cristian", "Two short restarts yesterday. The logs are in the team chat.", 26)
    say(78, "christopher", "The DAU number matches my manual count from the event logs.", 3)

    # ---- automation rules ----
    prog = cols["progress"].id
    blocked = cols["blocked"].id
    s.add_all([
        AutomationRule(name="Mark as Not updated after 5 days in progress", trigger="aging_over",
                       trigger_value="5", column_id=prog, action="flag_stale"),
        AutomationRule(name="Tell the tester when every subtask is checked", trigger="all_subtasks_done",
                       action="notify", action_value="{key} has every subtask checked: ready for testing. ({title})"),
        AutomationRule(name="Raise the priority of cards due within 2 days", trigger="due_within", trigger_value="2",
                       action="set_priority", action_value="high"),
        AutomationRule(name="Tell the team when a card is Blocked", trigger="moved_to_column",
                       column_id=blocked, action="notify",
                       action_value="{key} is now Blocked -- can anyone help unblock it?"),
    ])

    # ---- retrospective (Sprint 4) ----
    retro = RetroSession(name="Sprint 4 Team Review", fmt="wbi",
                         iteration_id=its[4].id, created_at=now() - timedelta(days=6))
    s.add(retro)
    s.flush()
    for cat, text, author, votes in [
        ("well", "Onboarding the two volunteer teams went smoothly", "daniel", 4),
        ("well", "The coordinator page found a stalled card on day one", "raul", 3),
        ("well", "Work limits stopped us from starting too many things", "cristian", 2),
        ("bottleneck", "Testing started too late in the sprint", "christopher", 5),
        ("bottleneck", "Queries were ready before the backend routes needed them", "raul", 2),
        ("bottleneck", "The staging server was slow on the first day", "cristian", 2),
        ("action", "Start testing each card as soon as it reaches In Review", "christopher", 3),
        ("action", "Add a work limit reminder to the daily meeting", "daniel", 2),
    ]:
        s.add(RetroItem(session_id=retro.id, category=cat, text=text, author=author,
                        votes=votes, card_id=None))

    # ---- success-measure support: logins, baseline, issues ----
    for d in range(0, 34):                       # logins exist since the login page (Sprint 3)
        day = date.today() - timedelta(days=d)
        weekday = day.weekday() < 5
        for uname, p in (("christopher", .92), ("cristian", .9), ("raul", .88), ("daniel", .8), ("masoud", .85)):
            if (weekday and RNG.random() < p) or (not weekday and RNG.random() < .05):
                ts = datetime(day.year, day.month, day.day, RNG.randint(8, 10), RNG.randint(0, 59))
                if ts <= now():
                    s.add(Login(user_id=users[uname].id, timestamp=ts))
    s.add(Baseline(key="sprint1_avg_lag_hours", value=120.0, recorded_at=now() - timedelta(days=49)))
    s.add_all([
        Issue(title="Login page was blank on some phone browsers", severity="critical", resolved=True,
              created_at=now() - timedelta(days=12), resolved_at=now() - timedelta(days=10)),
        Issue(title="Weekly export stops when a card has no assignee", severity="critical", resolved=False,
              created_at=now() - timedelta(days=2)),
        Issue(title="Progress bar text is cut off on small phones", severity="minor", resolved=False,
              created_at=now() - timedelta(days=3)),
    ])

    s.add(Setting(key="raul_is_admin", value="1"))
    s.add(Setting(key="team_all_admin", value="1"))
    s.flush()
    eng.sweep_time_rules(s, force=True)          # let the stale / due rules fire once
    s.add(Notification(message="Welcome! The 92 project cards (Sprints 1-5) have been loaded.",
                       level="info", created_at=now() - timedelta(minutes=1)))


def ensure_seed(s):
    """Create the project data the first time the app runs."""
    models.init_schema()
    if s.query(User).count() == 0:
        seed_all(s)
        s.commit()
        return True
    if s.query(User).filter(User.username == "masoud").first() is None:
        # older database: add the Product Owner and make Raul a Developer
        team = s.query(Team).first()
        s.add(User(username="masoud", display_name="Masoud Sadjadi - Product Owner", role="product_owner",
                   password_hash=generate_password_hash(os.environ.get("PW_MASOUD") or "masoud1234"),
                   team_id=team.id if team else None))
        raul = s.query(User).filter(User.username == "raul").first()
        if raul is not None and raul.role == "product_owner":
            raul.role = "developer"
        s.commit()
    if s.query(User).filter(User.username == "viewer").first() is None:
        team = s.query(Team).first()
        s.add(User(username="viewer", display_name="Viewer - Read only", role="viewer",
                   password_hash=generate_password_hash(os.environ.get("PW_VIEWER") or "viewer1234"),
                   team_id=team.id if team else None))
        s.commit()
    # older database: Masoud was saved without his last name (the username and password do not change)
    po = s.query(User).filter(User.username == "masoud", User.display_name == "Masoud - Product Owner").first()
    if po is not None:
        po.display_name = "Masoud Sadjadi - Product Owner"
        s.commit()
    for uname, display, role, pw in USERS:
        if uname in EXTRA_ACCOUNTS and s.query(User).filter(User.username == uname).first() is None:
            team = s.query(Team).first()
            s.add(User(username=uname, display_name=display, role=role,
                       password_hash=generate_password_hash(pw), team_id=team.id if team else None))
            s.commit()
    # one-time update: every team member is an Admin (applied once, so later changes in Settings are kept)
    if s.get(Setting, "team_all_admin") is None:
        for uname in ("daniel", "raul", "christopher", "cristian"):
            u = s.query(User).filter(User.username == uname).first()
            if u is not None:
                u.role = "admin"
        s.add(Setting(key="team_all_admin", value="1"))
        s.commit()
    # one-time update: Raul is an Admin (applied once, so later changes in Settings are kept)
    if s.get(Setting, "raul_is_admin") is None:
        raul = s.query(User).filter(User.username == "raul").first()
        if raul is not None:
            raul.role = "admin"
        s.add(Setting(key="raul_is_admin", value="1"))
        s.commit()
    return False


def reset_database():
    """Delete the database file so the next ensure_seed() loads the project data again."""
    models.SessionLocal.remove()
    models.engine.dispose()
    for suffix in ("", "-wal", "-shm"):
        path = models.DB_PATH + suffix
        if os.path.exists(path):
            os.remove(path)
    print("Database reset: starting from the project data.")


if __name__ == "__main__":
    if "--reset" in sys.argv:
        reset_database()
    sess = models.get_session()
    print("Seeded." if ensure_seed(sess) else "Database already has data (use --reset to start over).")

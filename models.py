"""models.py -- SQLAlchemy / SQLite schema for the FIU Scrumban board.

Everything the board needs to remember lives here: workflow columns (with
WIP limits), cards, subtasks, Definition-of-Done items, iterations, the
audit trail (``Event``), automation rules, retrospectives and the three
"success measure" tables carried over from Sprint 5 (logins, baselines,
issues).

Timestamps are naive local datetimes; the app runs for one team in one
timezone, and naive values keep the SQLite round-trips predictable.
"""
import os
from datetime import datetime

from sqlalchemy import (
    Boolean, Column as SAColumn, Date, DateTime, Float, ForeignKey, Integer,
    String, Text, create_engine,
)
from sqlalchemy.orm import (
    declarative_base, relationship, scoped_session, sessionmaker,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("SCRUMBAN_DB", os.path.join(BASE_DIR, "scrumban.db"))

engine = create_engine(
    f"sqlite:///{DB_PATH}",
    connect_args={"check_same_thread": False},
    future=True,
)
SessionLocal = scoped_session(
    sessionmaker(bind=engine, autoflush=True, expire_on_commit=False)
)
Base = declarative_base()


def now():
    return datetime.now().replace(microsecond=0)


# --------------------------------------------------------------------------
# Constants shared by the engine, the API and the templates
# --------------------------------------------------------------------------
ROLES = ("admin", "product_owner", "developer", "viewer")
ROLE_LABELS = {
    "admin": "Admin",
    "product_owner": "Product Owner",
    "developer": "Developer",
    "viewer": "Viewer",
}
PRIORITIES = ("critical", "high", "medium", "low")
TASK_TYPES = ("feature", "bug", "tech_debt", "research")
TASK_TYPE_LABELS = {
    "feature": "Feature", "bug": "Bug",
    "tech_debt": "Cleanup", "research": "Research",
}
CLASSES_OF_SERVICE = ("expedite", "fixed_date", "standard", "intangible")
COS_LABELS = {
    "expedite": "Urgent", "fixed_date": "Has a deadline",
    "standard": "Normal", "intangible": "No rush",
}
SIZES = ("XS", "S", "M", "L", "XL")
# Column "kinds" give a renamed column its meaning. The engine never looks at
# a column's *name*, only its kind, so admins can rename freely.
COLUMN_KINDS = ("backlog", "ready", "active", "review", "blocked", "done")


# --------------------------------------------------------------------------
# People
# --------------------------------------------------------------------------
class Team(Base):
    __tablename__ = "teams"
    id = SAColumn(Integer, primary_key=True)
    name = SAColumn(String(120), nullable=False)


class User(Base):
    __tablename__ = "users"
    id = SAColumn(Integer, primary_key=True)
    username = SAColumn(String(60), unique=True, nullable=False)
    password_hash = SAColumn(String(255), nullable=False)
    display_name = SAColumn(String(80), nullable=False)
    team_id = SAColumn(Integer, ForeignKey("teams.id"))
    role = SAColumn(String(20), nullable=False, default="developer")
    notif_seen_at = SAColumn(DateTime, default=lambda: datetime(2000, 1, 1))

    @property
    def initials(self):
        parts = (self.display_name or "?").split()
        return "".join(p[0] for p in parts[:2]).upper()

    def to_dict(self):
        return {
            "id": self.id, "username": self.username,
            "name": self.display_name, "initials": self.initials,
            "role": self.role,
        }


class Login(Base):
    __tablename__ = "logins"
    id = SAColumn(Integer, primary_key=True)
    user_id = SAColumn(Integer, ForeignKey("users.id"), nullable=False)
    timestamp = SAColumn(DateTime, nullable=False, default=now)


# --------------------------------------------------------------------------
# Board structure
# --------------------------------------------------------------------------
class Column(Base):
    __tablename__ = "columns"
    id = SAColumn(Integer, primary_key=True)
    name = SAColumn(String(80), nullable=False)
    kind = SAColumn(String(20), nullable=False, default="active")
    position = SAColumn(Integer, nullable=False, default=0)
    wip_limit = SAColumn(Integer)              # None = unlimited
    wip_mode = SAColumn(String(10), nullable=False, default="hard")  # hard|soft

    cards = relationship("Card", back_populates="column",
                         order_by="Card.rank")

    def to_dict(self, count=0):
        return {
            "id": self.id, "name": self.name, "kind": self.kind,
            "position": self.position, "wip_limit": self.wip_limit,
            "wip_mode": self.wip_mode, "count": count,
        }


class Epic(Base):
    __tablename__ = "epics"
    id = SAColumn(Integer, primary_key=True)
    name = SAColumn(String(120), nullable=False)


class Iteration(Base):
    __tablename__ = "iterations"
    id = SAColumn(Integer, primary_key=True)
    name = SAColumn(String(120), nullable=False)
    goal = SAColumn(Text, default="")
    start_date = SAColumn(Date, nullable=False)
    end_date = SAColumn(Date, nullable=False)
    status = SAColumn(String(12), nullable=False, default="planned")  # planned|active|closed
    closed_at = SAColumn(DateTime)

    @property
    def weeks(self):
        return max(1, round(((self.end_date - self.start_date).days + 1) / 7))


class Card(Base):
    __tablename__ = "cards"
    id = SAColumn(Integer, primary_key=True)
    title = SAColumn(String(240), nullable=False)
    description = SAColumn(Text, default="")
    column_id = SAColumn(Integer, ForeignKey("columns.id"), nullable=False)
    rank = SAColumn(Float, nullable=False, default=0.0)   # stack rank within a column
    priority = SAColumn(String(10), nullable=False, default="medium")
    task_type = SAColumn(String(12), nullable=False, default="feature")
    class_of_service = SAColumn(String(12), nullable=False, default="standard")
    size = SAColumn(String(2))                            # optional T-shirt size
    tags = SAColumn(String(240), default="")              # comma separated
    assignee_id = SAColumn(Integer, ForeignKey("users.id"))
    epic_id = SAColumn(Integer, ForeignKey("epics.id"))
    iteration_id = SAColumn(Integer, ForeignKey("iterations.id"))
    due_date = SAColumn(Date)
    created_at = SAColumn(DateTime, nullable=False, default=now)
    column_entered_at = SAColumn(DateTime, nullable=False, default=now)
    started_at = SAColumn(DateTime)      # first time it reached an "active" column
    completed_at = SAColumn(DateTime)    # set while it sits in a "done" column
    blocked = SAColumn(Boolean, nullable=False, default=False)
    block_reason = SAColumn(String(240))
    stale = SAColumn(Boolean, nullable=False, default=False)  # set by automation
    rollover_count = SAColumn(Integer, nullable=False, default=0)
    created_by = SAColumn(Integer, ForeignKey("users.id"))

    column = relationship("Column", back_populates="cards")
    assignee = relationship("User", foreign_keys=[assignee_id])
    epic = relationship("Epic")
    iteration = relationship("Iteration")
    subtasks = relationship("Subtask", cascade="all, delete-orphan",
                            order_by="Subtask.id", back_populates="card")
    dod_items = relationship("DoDItem", cascade="all, delete-orphan",
                             order_by="DoDItem.id", back_populates="card")
    comments = relationship("Comment", cascade="all, delete-orphan",
                            order_by="Comment.id", back_populates="card")

    @property
    def key(self):
        return f"SB-{self.id:02d}"

    @property
    def tag_list(self):
        return [t.strip() for t in (self.tags or "").split(",") if t.strip()]


class Subtask(Base):
    __tablename__ = "subtasks"
    id = SAColumn(Integer, primary_key=True)
    card_id = SAColumn(Integer, ForeignKey("cards.id"), nullable=False)
    title = SAColumn(String(240), nullable=False)
    done = SAColumn(Boolean, nullable=False, default=False)
    card = relationship("Card", back_populates="subtasks")


class DoDItem(Base):
    """One line of a card's Definition-of-Done checklist."""
    __tablename__ = "dod_items"
    id = SAColumn(Integer, primary_key=True)
    card_id = SAColumn(Integer, ForeignKey("cards.id"), nullable=False)
    text = SAColumn(String(240), nullable=False)
    checked = SAColumn(Boolean, nullable=False, default=False)
    source = SAColumn(String(40), default="card")   # global | <task type> | card
    card = relationship("Card", back_populates="dod_items")


class DoDTemplate(Base):
    """A reusable DoD checklist. task_type NULL means it applies to every card."""
    __tablename__ = "dod_templates"
    id = SAColumn(Integer, primary_key=True)
    name = SAColumn(String(120), nullable=False)
    task_type = SAColumn(String(12))
    items = SAColumn(Text, default="")        # newline separated

    def item_list(self):
        return [ln.strip() for ln in (self.items or "").splitlines() if ln.strip()]


class Comment(Base):
    __tablename__ = "comments"
    id = SAColumn(Integer, primary_key=True)
    card_id = SAColumn(Integer, ForeignKey("cards.id"), nullable=False)
    user_id = SAColumn(Integer, ForeignKey("users.id"), nullable=False)
    body = SAColumn(Text, nullable=False)
    timestamp = SAColumn(DateTime, nullable=False, default=now)
    card = relationship("Card", back_populates="comments")
    user = relationship("User")


# --------------------------------------------------------------------------
# Audit trail + automation
# --------------------------------------------------------------------------
class Event(Base):
    """Every change worth remembering. This is the audit trail *and* the
    raw material for the cumulative-flow, cycle-time and aging charts."""
    __tablename__ = "events"
    id = SAColumn(Integer, primary_key=True)
    card_id = SAColumn(Integer, index=True)       # no FK: history outlives deletes
    user = SAColumn(String(60), nullable=False, default="system")
    event_type = SAColumn(String(20), nullable=False, default="move", index=True)
    from_col_id = SAColumn(Integer)
    to_col_id = SAColumn(Integer)
    from_col = SAColumn(String(80))
    to_col = SAColumn(String(80))
    detail = SAColumn(Text, default="")
    timestamp = SAColumn(DateTime, nullable=False, default=now, index=True)
    resolved_at = SAColumn(DateTime)              # violations: when corrected
    rule_id = SAColumn(Integer)                   # automation de-duplication


class AutomationRule(Base):
    __tablename__ = "automation_rules"
    id = SAColumn(Integer, primary_key=True)
    name = SAColumn(String(160), nullable=False)
    trigger = SAColumn(String(30), nullable=False)
    trigger_value = SAColumn(String(40), default="")
    column_id = SAColumn(Integer)        # optional scope
    action = SAColumn(String(30), nullable=False)
    action_value = SAColumn(String(160), default="")
    enabled = SAColumn(Boolean, nullable=False, default=True)
    fired_count = SAColumn(Integer, nullable=False, default=0)


class Notification(Base):
    __tablename__ = "notifications"
    id = SAColumn(Integer, primary_key=True)
    user_id = SAColumn(Integer)          # None = whole team
    message = SAColumn(String(300), nullable=False)
    card_id = SAColumn(Integer)
    level = SAColumn(String(10), default="info")   # info|warning|critical
    created_at = SAColumn(DateTime, nullable=False, default=now)


class Setting(Base):
    __tablename__ = "settings"
    key = SAColumn(String(60), primary_key=True)
    value = SAColumn(Text)


# --------------------------------------------------------------------------
# Ceremonies
# --------------------------------------------------------------------------
class RetroSession(Base):
    __tablename__ = "retro_sessions"
    id = SAColumn(Integer, primary_key=True)
    name = SAColumn(String(160), nullable=False)
    fmt = SAColumn(String(10), nullable=False, default="ssc")   # ssc | wbi
    iteration_id = SAColumn(Integer, ForeignKey("iterations.id"))
    created_at = SAColumn(DateTime, nullable=False, default=now)
    items = relationship("RetroItem", cascade="all, delete-orphan",
                         order_by="RetroItem.id")


class RetroItem(Base):
    __tablename__ = "retro_items"
    id = SAColumn(Integer, primary_key=True)
    session_id = SAColumn(Integer, ForeignKey("retro_sessions.id"), nullable=False)
    category = SAColumn(String(20), nullable=False)
    text = SAColumn(String(300), nullable=False)
    author = SAColumn(String(60))
    votes = SAColumn(Integer, nullable=False, default=0)
    card_id = SAColumn(Integer)          # set once converted into a backlog card


# --------------------------------------------------------------------------
# Sprint 5 "success measures" support
# --------------------------------------------------------------------------
class Baseline(Base):
    __tablename__ = "baselines"
    key = SAColumn(String(60), primary_key=True)
    value = SAColumn(Float, nullable=False)
    recorded_at = SAColumn(DateTime, nullable=False, default=now)


class Issue(Base):
    __tablename__ = "issues"
    id = SAColumn(Integer, primary_key=True)
    title = SAColumn(String(240), nullable=False)
    severity = SAColumn(String(12), nullable=False, default="critical")
    resolved = SAColumn(Boolean, nullable=False, default=False)
    created_at = SAColumn(DateTime, nullable=False, default=now)
    resolved_at = SAColumn(DateTime)


def init_schema():
    Base.metadata.create_all(engine)


def get_session():
    return SessionLocal()

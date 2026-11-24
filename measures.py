"""measures.py -- the three Sprint 5 success measures, as computed gates.

    Measure 1  weekly DAU        >= 75 % of active users open the board on 3+ days a week
    Measure 2  self-correction   >= 80 % of work limit breaks fixed within 5 minutes
    Measure 3  lag reduction     >= 50 % drop in average column lag vs. the recorded Sprint 1 baseline

One function (``measure_summary``) answers "are we meeting our measures?" so
the metrics page, the coordinator view and the exports can never disagree.
"""
from collections import defaultdict
from datetime import datetime, timedelta

from models import Baseline, Event, Issue, Login, now
from scrumban_engine import column_segments, ordered_columns

MEASURE_THRESHOLDS = {
    "dau_pct": 75.0,
    "self_correction_pct": 80.0,
    "lag_reduction_pct": 50.0,
}
SELF_CORRECTION_WINDOW_SECONDS = 300
BASELINE_KEY = "sprint1_avg_lag_hours"


def get_baseline(s, key=BASELINE_KEY):
    row = s.get(Baseline, key)
    return row.value if row else None


def set_baseline(s, value, key=BASELINE_KEY):
    row = s.get(Baseline, key)
    if row is None:
        s.add(Baseline(key=key, value=value, recorded_at=now()))
    else:
        row.value, row.recorded_at = value, now()


def compute_dau(s, days=14):
    since = now() - timedelta(days=days)
    by_day = defaultdict(set)
    for lg in s.query(Login).filter(Login.timestamp >= since).all():
        by_day[lg.timestamp.date().isoformat()].add(lg.user_id)
    return [{"day": d, "users": len(u)} for d, u in sorted(by_day.items())]


def compute_dau_weekly(s, weeks=4):
    """Share of the week's active users who opened the board on 3+ distinct days."""
    since = now() - timedelta(days=weeks * 7)
    by_day = defaultdict(set)
    for lg in s.query(Login).filter(Login.timestamp >= since).all():
        by_day[lg.timestamp.date().isoformat()].add(lg.user_id)
    out = []
    today = now().date()
    for w in range(weeks):
        end = today - timedelta(days=w * 7)
        start = end - timedelta(days=7)
        per_user = defaultdict(int)
        for day, users in by_day.items():
            if start.isoformat() <= day <= end.isoformat():
                for u in users:
                    per_user[u] += 1
        active = len(per_user)
        three = sum(1 for n in per_user.values() if n >= 3)
        out.append({
            "window_start": start.isoformat(), "window_end": end.isoformat(),
            "active_users": active, "three_plus_days": three,
            "pct": round(three / active * 100, 1) if active else 0.0,
            "has_data": active > 0,
        })
    return out


def lag_hours(s):
    """Average hours a card sits in an active / review / blocked column
    before moving on (finished stays only)."""
    kinds = {c.id: c.kind for c in ordered_columns(s)}
    lags = [(g["end"] - g["start"]).total_seconds() / 3600.0
            for g in column_segments(s)
            if g["end"] and kinds.get(g["col_id"]) in ("active", "review", "blocked")]
    return (sum(lags) / len(lags) if lags else 0.0), len(lags)


def measure_stats(s):
    violations = s.query(Event).filter(Event.event_type == "violation").all()
    within = eventually = 0
    for v in violations:
        if v.resolved_at:
            eventually += 1
            if (v.resolved_at - v.timestamp).total_seconds() <= SELF_CORRECTION_WINDOW_SECONDS:
                within += 1
    total = len(violations)
    rate = within / total * 100 if total else 0.0
    avg, n = lag_hours(s)
    return {
        "total_violations": total, "self_corrected": within,
        "self_corrected_any": eventually,
        "self_correction_rate_pct": round(rate, 1),
        "avg_lag_hours": round(avg, 2), "lag_samples": n,
        "corrections_logged": s.query(Event).filter(Event.event_type == "correction").count(),
    }


def measure_summary(s):
    weekly = compute_dau_weekly(s, 4)
    latest = weekly[0]
    stats = measure_stats(s)
    baseline = get_baseline(s)
    reduction = None
    if baseline and baseline > 0 and stats["lag_samples"] > 0:
        reduction = round((baseline - stats["avg_lag_hours"]) / baseline * 100, 1)
    open_critical = s.query(Issue).filter(
        Issue.resolved.is_(False), Issue.severity == "critical").count()

    m1 = latest["has_data"] and latest["pct"] >= MEASURE_THRESHOLDS["dau_pct"]
    m2 = (stats["total_violations"] > 0
          and stats["self_correction_rate_pct"] >= MEASURE_THRESHOLDS["self_correction_pct"])
    m3 = reduction is not None and reduction >= MEASURE_THRESHOLDS["lag_reduction_pct"]
    return {
        "m1": {"pct": latest["pct"], "threshold": MEASURE_THRESHOLDS["dau_pct"],
               "pass": m1, "has_data": latest["has_data"],
               "window_start": latest["window_start"], "window_end": latest["window_end"],
               "active_users": latest["active_users"],
               "three_plus_days": latest["three_plus_days"]},
        "m2": {"pct": stats["self_correction_rate_pct"],
               "threshold": MEASURE_THRESHOLDS["self_correction_pct"],
               "pass": m2, "has_data": stats["total_violations"] > 0,
               "violations": stats["total_violations"],
               "corrected_within_5min": stats["self_corrected"],
               "corrected_eventually": stats["self_corrected_any"]},
        "m3": {"pct": reduction, "threshold": MEASURE_THRESHOLDS["lag_reduction_pct"],
               "pass": m3, "has_data": reduction is not None,
               "baseline_hours": baseline, "current_hours": stats["avg_lag_hours"],
               "samples": stats["lag_samples"]},
        "open_critical_issues": open_critical,
        "all_measures_pass": m1 and m2 and m3,
        "ready_for_sponsor": m1 and m2 and m3 and open_critical == 0,
        "weekly": weekly,
    }

"""Child-facing text for an already verified restriction; no policy decisions."""
from .gaming_penalty import active_penalties
from .rule_engine import _schedule_for_date


def restriction_popup(reasons, options, device_id, now):
    """Snapshot a compact, bounded v2 popup before the termination command."""
    details = []
    if "daily" in reasons:
        details.append("Daily budget: 0 min")
    if "weekly" in reasons:
        details.append("Weekly budget: 0 min")
    if "schedule" in reasons:
        start, end = _schedule_for_date(options, now.date())
        suffix = " (next day)" if start > end else ""
        details.append(f"Today's hours: {start:%H:%M}–{end:%H:%M}{suffix}")
    if "penalty" in reasons:
        cancelled = any(row["cancel_today"] for row in
                        active_penalties(options, device_id, now))
        details.append("Gaming cancelled today" if cancelled else "Penalty: 0 min")
    if "suspended" in reasons:
        details.append("Gaming disabled by your parent")
    if any(reason.startswith("game:") for reason in reasons):
        details.append("Game budget: 0 min")
    if not details:
        details.append("Gaming is not allowed right now")
    heading = ("Outside gaming hours" if reasons == ["schedule"]
               else "Gaming is restricted" if any(r in reasons for r in ("suspended", "penalty"))
               else "Gaming time is over")
    # Compact labels and fixed format keep the text within the popup wire limit.
    # Preserve the reason for each supported restriction, even when several apply.
    return {"heading": heading, "description": "; ".join(details),
            "countdown_running": False,
            "buttons": [{"id": "ok", "text": "OK", "color": "neutral"}]}

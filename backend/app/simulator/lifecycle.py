from datetime import UTC, datetime, timedelta

ORDER_STAGES: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)

STAGE_OFFSETS_SECONDS: dict[str, int] = {
    "PLACED": 0,
    "ACCEPTED": 15,
    "PREPARING": 45,
    "OUT_FOR_DELIVERY": 120,
}


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def compute_order_status(
    placed_at: datetime,
    eta_minutes: int,
    cancelled_at: datetime | None = None,
    *,
    now_utc: datetime | None = None,
) -> str:
    """Deterministically compute current order status from timestamps."""
    if cancelled_at is not None:
        return "CANCELLED"

    now = _ensure_utc(now_utc or datetime.now(UTC))
    placed = _ensure_utc(placed_at)
    elapsed = max(0.0, (now - placed).total_seconds())
    delivered_after = max(eta_minutes * 60, 180)

    if elapsed >= delivered_after:
        return "DELIVERED"
    if elapsed >= STAGE_OFFSETS_SECONDS["OUT_FOR_DELIVERY"]:
        return "OUT_FOR_DELIVERY"
    if elapsed >= STAGE_OFFSETS_SECONDS["PREPARING"]:
        return "PREPARING"
    if elapsed >= STAGE_OFFSETS_SECONDS["ACCEPTED"]:
        return "ACCEPTED"
    return "PLACED"


def compute_timeline(
    placed_at: datetime,
    eta_minutes: int,
    cancelled_at: datetime | None = None,
    *,
    now_utc: datetime | None = None,
) -> list[dict[str, str]]:
    """Build ordered status timeline events up to the current timestamp."""
    now = _ensure_utc(now_utc or datetime.now(UTC))
    placed = _ensure_utc(placed_at)
    delivered_after = max(eta_minutes * 60, 180)

    events: list[dict[str, str]] = []
    stage_times = [
        ("PLACED", placed),
        ("ACCEPTED", placed + timedelta(seconds=STAGE_OFFSETS_SECONDS["ACCEPTED"])),
        ("PREPARING", placed + timedelta(seconds=STAGE_OFFSETS_SECONDS["PREPARING"])),
        (
            "OUT_FOR_DELIVERY",
            placed + timedelta(seconds=STAGE_OFFSETS_SECONDS["OUT_FOR_DELIVERY"]),
        ),
        ("DELIVERED", placed + timedelta(seconds=delivered_after)),
    ]

    cutoff = _ensure_utc(cancelled_at) if cancelled_at is not None else now
    for stage, ts in stage_times:
        if ts <= cutoff:
            events.append({"status": stage, "occurred_at": ts.isoformat()})

    if cancelled_at is not None:
        events.append({"status": "CANCELLED", "occurred_at": cutoff.isoformat()})

    return events


def can_cancel(status: str) -> bool:
    """Orders can only be cancelled before PREPARING."""
    return status in {"PLACED", "ACCEPTED"}

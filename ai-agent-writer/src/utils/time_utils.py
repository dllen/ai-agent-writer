from datetime import datetime, timedelta


def current_timestamp_folder() -> str:
    return datetime.now().strftime("%Y%m%d%H%M")


def within_last_24h(dt_iso: str) -> bool:
    try:
        dt = datetime.fromisoformat(dt_iso.replace("Z", "+00:00"))
    except Exception:
        return False
    return datetime.now(tz=dt.tzinfo) - dt <= timedelta(hours=24)
from src.utils.time_utils import current_timestamp_folder, within_last_24h
from datetime import datetime, timedelta, timezone


def test_timestamp_format():
    ts = current_timestamp_folder()
    assert len(ts) == 12
    assert ts.isdigit()


def test_within_last_24h_true():
    dt = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    assert within_last_24h(dt) is True


def test_within_last_24h_false():
    dt = (datetime.now(timezone.utc) - timedelta(hours=26)).isoformat()
    assert within_last_24h(dt) is False
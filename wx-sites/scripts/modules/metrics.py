import json
import time
from typing import Dict, Any


class Metrics:
    def __init__(self):
        self.data: Dict[str, Any] = {
            "timers": {},
            "counters": {},
        }

    def start(self, name: str):
        self.data.setdefault("timers", {})[name] = {"start": time.monotonic(), "end": None, "duration": None}

    def stop(self, name: str):
        t = self.data.get("timers", {}).get(name)
        if t and t.get("start") is not None:
            t["end"] = time.monotonic()
            t["duration"] = t["end"] - t["start"]

    def inc(self, name: str, value: int = 1):
        self.data.setdefault("counters", {}).setdefault(name, 0)
        self.data["counters"][name] += value

    def dump_json(self, path: str):
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
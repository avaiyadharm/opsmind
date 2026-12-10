"""Entry point: ``python -m agent.main [--once]``."""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time

from agent.config import AgentConfig


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": self.formatTime(record), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="OpsMind monitoring agent")
    ap.add_argument("--once", action="store_true", help="collect one snapshot, print JSON and exit (no network)")
    ap.add_argument("--log-level", default="INFO")
    args = ap.parse_args(argv)

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=args.log_level.upper(), handlers=[handler])

    config = AgentConfig.from_env()
    if args.once:
        from agent.collectors import CollectorFactory
        from agent.monitor import build_event

        collectors = CollectorFactory.create_all(config)
        time.sleep(1.0)  # need two samples for rate/percent deltas
        snap = {c.name: c.safe_collect() for c in collectors}
        event = build_event(snap)
        event["system"] = snap["system"]
        event["processes"] = event["processes"][:5]
        print(json.dumps(event, indent=2, default=str))
        return 0

    from agent.monitor import Monitor

    Monitor(config).run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

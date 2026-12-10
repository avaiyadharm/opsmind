"""Agent configuration loaded from environment variables (prefix ``OPSMIND_AGENT_``).

All values have safe defaults so ``python -m agent.main --once`` works with no setup.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str) -> str:
    return os.environ.get(f"OPSMIND_AGENT_{name}", default)


@dataclass(frozen=True)
class AgentConfig:
    backend_url: str = "http://localhost:8000"
    # Enrollment key (from backend) used once to register; the agent then stores its own token.
    enrollment_key: str = ""
    collection_interval: float = 5.0
    heartbeat_interval: float = 30.0
    batch_size: int = 20
    queue_maxsize: int = 256
    buffer_max_rows: int = 50_000
    top_processes: int = 15
    state_dir: Path = field(default_factory=lambda: Path.home() / ".opsmind-agent")
    log_files: tuple[str, ...] = ()
    health_checks: tuple[str, ...] = ()
    verify_tls: bool = True
    request_timeout: float = 10.0
    use_procfs: bool = True  # prefer direct /proc parsing on Linux

    @classmethod
    def from_env(cls) -> AgentConfig:
        def tup(v: str) -> tuple[str, ...]:
            return tuple(x.strip() for x in v.split(",") if x.strip())

        return cls(
            backend_url=_env("BACKEND_URL", cls.backend_url).rstrip("/"),
            enrollment_key=_env("ENROLLMENT_KEY", ""),
            collection_interval=max(1.0, float(_env("INTERVAL", "5"))),
            heartbeat_interval=float(_env("HEARTBEAT_INTERVAL", "30")),
            batch_size=int(_env("BATCH_SIZE", "20")),
            queue_maxsize=int(_env("QUEUE_MAXSIZE", "256")),
            buffer_max_rows=int(_env("BUFFER_MAX_ROWS", "50000")),
            top_processes=int(_env("TOP_PROCESSES", "15")),
            state_dir=Path(_env("STATE_DIR", str(Path.home() / ".opsmind-agent"))).expanduser(),
            log_files=tup(_env("LOG_FILES", "")),
            health_checks=tup(_env("HEALTH_CHECKS", "")),
            verify_tls=_env("VERIFY_TLS", "true").lower() != "false",
            request_timeout=float(_env("TIMEOUT", "10")),
            use_procfs=_env("USE_PROCFS", "true").lower() != "false",
        )

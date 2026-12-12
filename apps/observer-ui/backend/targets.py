import hashlib
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Target:
    id: str
    kind: str
    name: str
    address: str = ""
    check: str = ""

    @property
    def identity(self):
        return hashlib.sha256(
            repr((self.kind, self.address, self.check)).encode()
        ).hexdigest()

    @property
    def spec(self):
        return self.id, self.name, self.kind, self.kind


def load_targets(path):
    try:
        rows = tomllib.loads(path.read_text()).get("targets", [])
    except FileNotFoundError:
        return {}
    if not isinstance(rows, list):
        raise ValueError("targets must be an array")
    targets = {}
    for row in rows:
        if not isinstance(row, dict) or not all(
            isinstance(v, str) and v.strip() for v in row.values()
        ):
            raise ValueError("invalid target fields")
        key, kind, name = (row.get(k, "") for k in ("id", "kind", "name"))
        if not re.fullmatch("[A-Za-z0-9_-]{1,64}", key) or key in targets or not name:
            raise ValueError("invalid or duplicate target")
        fields = {"id", "kind", "name"}
        address = check = ""
        if kind in ("mcp", "tunnel"):
            fields.update(("url", "check"))
            address, check = row.get("url", ""), row.get("check", "")
            url = urlsplit(address)
            if (
                url.scheme not in ("http", "https")
                or url.hostname not in ("127.0.0.1", "::1", "localhost")
                or url.username is not None
                or url.port == 0
                or url.query
                or url.fragment
                or check not in ("health", "readiness")
            ):
                raise ValueError("invalid loopback check")
        elif kind == "sqlite":
            fields.add("path")
            if not Path(row.get("path", "")).is_absolute():
                raise ValueError("absolute database path required")
            address = str(Path(row["path"]).resolve())
        elif kind != "local":
            raise ValueError("invalid kind")
        if set(row) != fields:
            raise ValueError("unexpected target fields")
        targets[key] = Target(key, kind, name, address, check)
    return targets


def local_targets(database: str | Path | None) -> dict[str, Target]:
    """Explicit start:local profile. Never create the product database."""
    if database is None:
        state = Path(os.getenv("XDG_STATE_HOME") or Path.home() / ".local/state")
        configured = os.getenv("UTILITY_MCP_MEASUREMENT_FILE")
        if configured == "":
            raise ValueError("measurement path is empty")
        base = (
            Path(configured).expanduser()
            if configured
            else state / "utility-mcp/measurement.sqlite3"
        )
        if os.getenv("UTILITY_MCP_INSTANCE_MODE", "production") != "production":
            raise ValueError(
                "set NODEPULSE_MEASUREMENT_DB explicitly for non-production"
            )
        database = (
            base
            if base.parent.name == "production"
            else base.parent / "production" / base.name
        )
    if not database:
        raise ValueError("measurement path is empty")
    path = Path(database).expanduser().resolve()
    return {
        "local": Target("local", "local", "백엔드 실행 환경"),
        "measurement": Target(
            "measurement", "sqlite", "Utility MCP 계측 DB", str(path)
        ),
    }

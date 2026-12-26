"""Unified Database Adapter: Turso Cloud Edge SQLite (HTTP v2 Pipeline) with automatic local SQLite fallback."""

from __future__ import annotations

import base64
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx

from src.config import TURSO_AUTH_TOKEN, TURSO_DATABASE_URL, VAULT_DB_PATH


class _TursoCursorResult:
    """Lightweight dict-row wrapper matching sqlite3.Row access patterns."""

    def __init__(self, rows: List[Dict[str, Any]]) -> None:
        self._rows = rows

    def fetchall(self) -> List[Dict[str, Any]]:
        return self._rows

    def fetchone(self) -> Optional[Dict[str, Any]]:
        return self._rows[0] if self._rows else None


class _TursoConnection:
    """Minimal Turso HTTP v2 pipeline client supporting parameterized queries and BLOBs."""

    def __init__(self, http_url: str, auth_token: str) -> None:
        self.pipeline_url = f"{http_url.rstrip('/')}/v2/pipeline"
        self.headers = {
            "Authorization": f"Bearer {auth_token}",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _encode_arg(val: Any) -> Dict[str, Any]:
        if val is None:
            return {"type": "null"}
        if isinstance(val, bool):
            return {"type": "integer", "value": "1" if val else "0"}
        if isinstance(val, int):
            return {"type": "integer", "value": str(val)}
        if isinstance(val, float):
            return {"type": "float", "value": val}
        if isinstance(val, (bytes, bytearray)):
            return {"type": "blob", "base64": base64.b64encode(bytes(val)).decode("ascii")}
        return {"type": "text", "value": str(val)}

    @staticmethod
    def _decode_cell(cell: Dict[str, Any]) -> Any:
        ctype = cell.get("type")
        if ctype == "null":
            return None
        if ctype == "integer":
            return int(cell["value"])
        if ctype == "float":
            return float(cell["value"])
        if ctype == "blob":
            return base64.b64decode(cell["base64"])
        return cell.get("value")

    def _run_requests(self, requests_payload: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        payload = {"requests": requests_payload + [{"type": "close"}]}
        with httpx.Client(timeout=12.0) as client:
            resp = client.post(self.pipeline_url, headers=self.headers, json=payload)
            resp.raise_for_status()
            data = resp.json()
        results = data.get("results", [])
        for r in results:
            if r.get("type") == "error":
                raise RuntimeError(f"Turso SQL error: {r.get('error', {}).get('message', 'unknown')}")
        return results

    def execute(self, sql: str, params: Sequence[Any] = ()) -> _TursoCursorResult:
        stmt: Dict[str, Any] = {"sql": sql}
        if params:
            stmt["args"] = [self._encode_arg(p) for p in params]
        results = self._run_requests([{"type": "execute", "stmt": stmt}])
        res_obj = results[0].get("response", {}).get("result", {})
        cols = [c.get("name") for c in res_obj.get("cols", [])]
        parsed_rows: List[Dict[str, Any]] = []
        for raw_row in res_obj.get("rows", []):
            parsed_rows.append({col: self._decode_cell(cell) for col, cell in zip(cols, raw_row)})
        return _TursoCursorResult(parsed_rows)

    def executemany(self, sql: str, seq_of_params: Sequence[Sequence[Any]]) -> None:
        reqs = [
            {"type": "execute", "stmt": {"sql": sql, "args": [self._encode_arg(p) for p in params]}}
            for params in seq_of_params
        ]
        if reqs:
            self._run_requests(reqs)

    def executescript(self, script: str) -> None:
        statements = [s.strip() for s in script.split(";") if s.strip() and not s.strip().startswith("--")]
        reqs = [{"type": "execute", "stmt": {"sql": s}} for s in statements]
        if reqs:
            self._run_requests(reqs)

    def __enter__(self) -> "_TursoConnection":
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        return None


class _ClosingSQLiteConnection:
    """Context manager wrapper ensuring sqlite3.Connection commits AND closes cleanly on exit."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)

    def __enter__(self) -> sqlite3.Connection:
        self._conn.__enter__()
        return self._conn

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            self._conn.__exit__(exc_type, exc, tb)
        finally:
            self._conn.close()


class DatabaseClient:
    """
    Unified database client:
    - Uses Turso Cloud Edge SQLite when TURSO_DATABASE_URL & TURSO_AUTH_TOKEN are configured.
    - Falls back cleanly to local SQLite (data/knowledge_vault.db) otherwise.
    """

    def __init__(self, local_db_path: Path = VAULT_DB_PATH) -> None:
        self.local_db_path = local_db_path
        self.local_db_path.parent.mkdir(parents=True, exist_ok=True)
        self.turso_http_url = self._normalize_turso_url(TURSO_DATABASE_URL)
        self.turso_token = TURSO_AUTH_TOKEN
        self.is_cloud = bool(self.turso_http_url and self.turso_token)

    @staticmethod
    def _normalize_turso_url(raw_url: str) -> str:
        url = (raw_url or "").strip()
        if not url:
            return ""
        if url.startswith("libsql://"):
            return "https://" + url[len("libsql://") :]
        return url

    def get_backend_info(self) -> Dict[str, Any]:
        return {
            "backend": "turso_cloud" if self.is_cloud else "local_sqlite",
            "persistent_cloud": self.is_cloud,
            "label": "🟢 Turso 雲端永久資料庫 (Edge SQLite)" if self.is_cloud else "🟡 本機 SQLite（設定 TURSO_DATABASE_URL 即可升級雲端永久保存）",
        }

    def connect(self):
        if self.is_cloud:
            return _TursoConnection(self.turso_http_url, self.turso_token)
        conn = sqlite3.connect(str(self.local_db_path))
        conn.row_factory = sqlite3.Row
        return _ClosingSQLiteConnection(conn)

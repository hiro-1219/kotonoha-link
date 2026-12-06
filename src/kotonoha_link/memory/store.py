from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path

from kotonoha_link.memory.models import Association, EpisodicMemory, SemanticMemory


def default_memory_dir() -> Path:
    home = Path.home()
    current = home / ".kotonoha-link" / "memory"
    legacy = home / ".cursor-voice" / "memory"
    if not (current / "memory.db").is_file() and (legacy / "memory.db").is_file():
        return legacy
    return current


def resolve_store_path(store_dir: Path | None) -> Path:
    base = store_dir or default_memory_dir()
    base.mkdir(parents=True, exist_ok=True)
    return base / "memory.db"


def _dt_to_str(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _str_to_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def _json_list(values: list[str]) -> str:
    return json.dumps(values, ensure_ascii=False)


def _load_list(raw: str | None) -> list[str]:
    if not raw:
        return []
    return json.loads(raw)


class MemoryStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS episodic (
                id TEXT PRIMARY KEY,
                session_id TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                user_text TEXT NOT NULL,
                assistant_text TEXT NOT NULL,
                keywords TEXT NOT NULL,
                entities TEXT NOT NULL,
                strength REAL NOT NULL,
                last_accessed TEXT,
                access_count INTEGER NOT NULL DEFAULT 0,
                consolidated_at TEXT
            );
            CREATE TABLE IF NOT EXISTS semantic (
                id TEXT PRIMARY KEY,
                category TEXT NOT NULL,
                content TEXT NOT NULL,
                confidence REAL NOT NULL,
                source_episode_ids TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                strength REAL NOT NULL,
                keywords TEXT NOT NULL,
                entities TEXT NOT NULL,
                content_norm TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS associations (
                from_id TEXT NOT NULL,
                to_id TEXT NOT NULL,
                weight REAL NOT NULL,
                PRIMARY KEY (from_id, to_id)
            );
            CREATE INDEX IF NOT EXISTS idx_episodic_session ON episodic(session_id);
            CREATE INDEX IF NOT EXISTS idx_episodic_consolidated ON episodic(consolidated_at);
            CREATE INDEX IF NOT EXISTS idx_semantic_norm ON semantic(category, content_norm);
            """
        )
        self._conn.commit()

    def insert_episode(self, episode: EpisodicMemory) -> None:
        self._conn.execute(
            """
            INSERT INTO episodic (
                id, session_id, timestamp, user_text, assistant_text,
                keywords, entities, strength, last_accessed, access_count, consolidated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                episode.id,
                episode.session_id,
                _dt_to_str(episode.timestamp),
                episode.user_text,
                episode.assistant_text,
                _json_list(episode.keywords),
                _json_list(episode.entities),
                episode.strength,
                _dt_to_str(episode.last_accessed),
                episode.access_count,
                _dt_to_str(episode.consolidated_at),
            ),
        )
        self._conn.commit()

    def update_episode(self, episode: EpisodicMemory) -> None:
        self._conn.execute(
            """
            UPDATE episodic SET
                strength = ?, last_accessed = ?, access_count = ?, consolidated_at = ?
            WHERE id = ?
            """,
            (
                episode.strength,
                _dt_to_str(episode.last_accessed),
                episode.access_count,
                _dt_to_str(episode.consolidated_at),
                episode.id,
            ),
        )
        self._conn.commit()

    def list_episodes(
        self,
        *,
        exclude_session_id: str | None = None,
        unconsolidated_only: bool = False,
    ) -> list[EpisodicMemory]:
        clauses: list[str] = []
        params: list[object] = []
        if exclude_session_id:
            clauses.append("session_id != ?")
            params.append(exclude_session_id)
        if unconsolidated_only:
            clauses.append("consolidated_at IS NULL")
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self._conn.execute(
            f"SELECT * FROM episodic {where} ORDER BY timestamp DESC",
            params,
        ).fetchall()
        return [self._row_to_episode(row) for row in rows]

    def get_episode(self, episode_id: str) -> EpisodicMemory | None:
        row = self._conn.execute(
            "SELECT * FROM episodic WHERE id = ?", (episode_id,)
        ).fetchone()
        return self._row_to_episode(row) if row else None

    def delete_episode(self, episode_id: str) -> None:
        self._conn.execute("DELETE FROM episodic WHERE id = ?", (episode_id,))
        self._conn.execute(
            "DELETE FROM associations WHERE from_id = ? OR to_id = ?",
            (episode_id, episode_id),
        )
        self._conn.commit()

    def insert_semantic(self, memory: SemanticMemory, content_norm: str) -> None:
        self._conn.execute(
            """
            INSERT INTO semantic (
                id, category, content, confidence, source_episode_ids,
                created_at, updated_at, strength, keywords, entities, content_norm
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                memory.id,
                memory.category,
                memory.content,
                memory.confidence,
                _json_list(memory.source_episode_ids),
                _dt_to_str(memory.created_at),
                _dt_to_str(memory.updated_at),
                memory.strength,
                _json_list(memory.keywords),
                _json_list(memory.entities),
                content_norm,
            ),
        )
        self._conn.commit()

    def update_semantic(self, memory: SemanticMemory, content_norm: str) -> None:
        self._conn.execute(
            """
            UPDATE semantic SET
                content = ?, confidence = ?, source_episode_ids = ?,
                updated_at = ?, strength = ?, keywords = ?, entities = ?
            WHERE id = ?
            """,
            (
                memory.content,
                memory.confidence,
                _json_list(memory.source_episode_ids),
                _dt_to_str(memory.updated_at),
                memory.strength,
                _json_list(memory.keywords),
                _json_list(memory.entities),
                memory.id,
            ),
        )
        self._conn.commit()

    def find_semantic_by_norm(
        self, category: str, content_norm: str
    ) -> SemanticMemory | None:
        row = self._conn.execute(
            "SELECT * FROM semantic WHERE category = ? AND content_norm = ?",
            (category, content_norm),
        ).fetchone()
        return self._row_to_semantic(row) if row else None

    def list_semantic(self) -> list[SemanticMemory]:
        rows = self._conn.execute(
            "SELECT * FROM semantic ORDER BY updated_at DESC"
        ).fetchall()
        return [self._row_to_semantic(row) for row in rows]

    def delete_semantic(self, memory_id: str) -> None:
        self._conn.execute("DELETE FROM semantic WHERE id = ?", (memory_id,))
        self._conn.execute(
            "DELETE FROM associations WHERE from_id = ? OR to_id = ?",
            (memory_id, memory_id),
        )
        self._conn.commit()

    def upsert_association(self, association: Association) -> None:
        self._conn.execute(
            """
            INSERT INTO associations (from_id, to_id, weight)
            VALUES (?, ?, ?)
            ON CONFLICT(from_id, to_id) DO UPDATE SET weight = excluded.weight
            """,
            (association.from_id, association.to_id, association.weight),
        )
        self._conn.commit()

    def get_neighbors(self, memory_id: str) -> list[tuple[str, float]]:
        rows = self._conn.execute(
            """
            SELECT to_id AS neighbor_id, weight FROM associations WHERE from_id = ?
            UNION
            SELECT from_id AS neighbor_id, weight FROM associations WHERE to_id = ?
            """,
            (memory_id, memory_id),
        ).fetchall()
        return [(row["neighbor_id"], row["weight"]) for row in rows]

    def clear_all(self) -> None:
        self._conn.executescript(
            "DELETE FROM associations; DELETE FROM semantic; DELETE FROM episodic;"
        )
        self._conn.commit()

    def _row_to_episode(self, row: sqlite3.Row) -> EpisodicMemory:
        return EpisodicMemory(
            id=row["id"],
            session_id=row["session_id"],
            timestamp=_str_to_dt(row["timestamp"]) or datetime.now(),
            user_text=row["user_text"],
            assistant_text=row["assistant_text"],
            keywords=_load_list(row["keywords"]),
            entities=_load_list(row["entities"]),
            strength=row["strength"],
            last_accessed=_str_to_dt(row["last_accessed"]),
            access_count=row["access_count"],
            consolidated_at=_str_to_dt(row["consolidated_at"]),
        )

    def _row_to_semantic(self, row: sqlite3.Row) -> SemanticMemory:
        return SemanticMemory(
            id=row["id"],
            category=row["category"],
            content=row["content"],
            confidence=row["confidence"],
            source_episode_ids=_load_list(row["source_episode_ids"]),
            created_at=_str_to_dt(row["created_at"]),
            updated_at=_str_to_dt(row["updated_at"]),
            strength=row["strength"],
            keywords=_load_list(row["keywords"]),
            entities=_load_list(row["entities"]),
        )

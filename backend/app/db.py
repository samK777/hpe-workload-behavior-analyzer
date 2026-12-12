"""Storage. Uses Supabase when keys are set in .env, otherwise an in-memory store (for tests and offline use).
Only this file talks to the database."""
import threading
import uuid
from datetime import datetime, timezone

from . import config

TABLES = ["jobs", "incidents", "fixes", "rollbacks", "optimiser_results"]


def now():
    return datetime.now(timezone.utc).isoformat()


def new_id():
    return str(uuid.uuid4())


def is_id(s):
    try:
        uuid.UUID(str(s))
        return True
    except ValueError:
        return False


class MemoryStore:
    name = "memory"

    def __init__(self):
        self._t = {t: {} for t in TABLES}
        self._lock = threading.Lock()

    def insert(self, table, row):
        row = {"id": new_id(), "created_at": now(), **row}
        with self._lock:
            self._t[table][row["id"]] = dict(row)
        return row

    def update(self, table, id_, fields):
        with self._lock:
            row = self._t[table].get(id_)
            if row is None:
                return None
            row.update(fields)
            return dict(row)

    def get(self, table, id_):
        row = self._t[table].get(id_)
        return dict(row) if row else None

    def list(self, table, limit=50, **eq):
        rows = [r for r in self._t[table].values() if all(r.get(k) == v for k, v in eq.items())]
        rows.sort(key=lambda r: r["created_at"], reverse=True)
        return [dict(r) for r in rows[:limit]]


class SupabaseStore:
    name = "supabase"

    def __init__(self, url, key):
        from supabase import create_client
        self.c = create_client(url, key)

    def insert(self, table, row):
        row = {"id": new_id(), "created_at": now(), **row}
        return self.c.table(table).insert(row).execute().data[0]

    def update(self, table, id_, fields):
        data = self.c.table(table).update(fields).eq("id", id_).execute().data
        return data[0] if data else None

    def get(self, table, id_):
        if not is_id(id_):                        # Postgres answers a malformed id with an error, not with "nothing found"
            return None
        data = self.c.table(table).select("*").eq("id", id_).limit(1).execute().data
        return data[0] if data else None

    def list(self, table, limit=50, **eq):
        q = self.c.table(table).select("*")
        for k, v in eq.items():
            q = q.eq(k, v)
        return q.order("created_at", desc=True).limit(limit).execute().data


def make_store():
    if config.SUPABASE_URL and config.SUPABASE_KEY:
        return SupabaseStore(config.SUPABASE_URL, config.SUPABASE_KEY)
    return MemoryStore()


store = make_store()

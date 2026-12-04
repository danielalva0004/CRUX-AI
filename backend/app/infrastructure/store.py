import sqlite3,json,os
from pathlib import Path
from datetime import datetime,timezone

def now(): return datetime.now(timezone.utc).isoformat()
class Store:
    def __init__(self,path=None):
        self.path=Path(path or os.getenv('CRUX_DB','data/crux.sqlite3')); self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.connect() as c:
            c.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL)')
    def connect(self):
        c=sqlite3.connect(self.path,timeout=10); c.execute('PRAGMA foreign_keys=ON'); return c
    def save(self,r):
        with self.connect() as c: c.execute('INSERT INTO runs VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(r['id'],r['created'],json.dumps(r,ensure_ascii=False)))
    def get(self,id):
        with self.connect() as c: row=c.execute('SELECT payload FROM runs WHERE id=?',(id,)).fetchone()
        return json.loads(row[0]) if row else None
    def list(self):
        with self.connect() as c: rows=c.execute('SELECT payload FROM runs ORDER BY created DESC').fetchall()
        return [json.loads(r[0]) for r in rows]
    def delete(self,id):
        with self.connect() as c: c.execute('DELETE FROM runs WHERE id=?',(id,))

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path


def now():
    return datetime.now(timezone.utc).isoformat()


class Store:
    def __init__(self, path=None):
        self.path = Path(path or os.getenv('CRUX_DB', 'data/crux.sqlite3'))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created TEXT NOT NULL, payload TEXT NOT NULL)')
            db.execute('''
                CREATE TABLE IF NOT EXISTS prompt_numbers (
                    number INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL UNIQUE REFERENCES runs(id) ON DELETE CASCADE
                )
            ''')
            db.execute('''
                INSERT INTO prompt_numbers (run_id)
                SELECT runs.id FROM runs
                LEFT JOIN prompt_numbers ON prompt_numbers.run_id = runs.id
                WHERE prompt_numbers.run_id IS NULL
                ORDER BY runs.created, runs.id
            ''')

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.execute('PRAGMA foreign_keys=ON')
        return db

    def save(self, run):
        with closing(self.connect()) as db, db:
            payload = json.dumps({key: value for key, value in run.items() if key != 'prompt_number'}, ensure_ascii=False)
            db.execute(
                'INSERT INTO runs VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                (run['id'], run['created'], payload),
            )
            db.execute('''
                INSERT INTO prompt_numbers (run_id)
                SELECT ? WHERE NOT EXISTS (SELECT 1 FROM prompt_numbers WHERE run_id = ?)
            ''', (run['id'], run['id']))
            number, = db.execute(
                'SELECT number FROM prompt_numbers WHERE run_id = ?', (run['id'],),
            ).fetchone()
        run['prompt_number'] = number

    @staticmethod
    def _decode(row):
        payload, number = row
        run = json.loads(payload)
        run['prompt_number'] = number
        return run

    def get(self, run_id):
        with closing(self.connect()) as db:
            row = db.execute('''
                SELECT runs.payload, prompt_numbers.number FROM runs
                JOIN prompt_numbers ON prompt_numbers.run_id = runs.id
                WHERE runs.id = ?
            ''', (run_id,)).fetchone()
        return self._decode(row) if row else None

    def list(self):
        with closing(self.connect()) as db:
            rows = db.execute('''
                SELECT runs.payload, prompt_numbers.number FROM runs
                JOIN prompt_numbers ON prompt_numbers.run_id = runs.id
                ORDER BY runs.created DESC
            ''').fetchall()
        return [self._decode(row) for row in rows]

    def delete(self, run_id):
        with closing(self.connect()) as db, db:
            db.execute('DELETE FROM runs WHERE id = ?', (run_id,))

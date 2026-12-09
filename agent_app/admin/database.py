"""Use the account database for private operations and the mail queue."""

import sqlite3
from contextlib import closing, contextmanager

from ..auth.service import database_path


@contextmanager
def connect(*, write: bool = False):
    with closing(sqlite3.connect(database_path(), timeout=10)) as db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        with db:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db

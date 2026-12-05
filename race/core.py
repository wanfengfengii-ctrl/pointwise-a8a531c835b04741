from contextlib import contextmanager
import sqlite3


class Problem(Exception):
    def __init__(self, status, code):
        super().__init__(code)
        self.status = status
        self.code = code


class Response(Exception):
    """Raised when a dispatch must return a non-200 JSON body without an error code."""

    def __init__(self, status, body):
        super().__init__(str(status))
        self.status = status
        self.body = body


def text(value, field):
    if not isinstance(value, str) or not value or value != value.strip() or not value.isprintable():
        raise Problem(400, f'invalid_{field}')
    return value


def boolean(value, field):
    if type(value) is not bool:
        raise Problem(400, f'invalid_{field}')
    return value


def integer(value, field, minimum=0):
    if type(value) is not int or not minimum <= value <= 2**63 - 1:
        raise Problem(400, f'invalid_{field}')
    return value


@contextmanager
def database(path, *, write=False):
    db = sqlite3.connect(path, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA foreign_keys = ON')
        if write:
            db.execute('BEGIN IMMEDIATE')
        with db:
            yield db
    finally:
        db.close()

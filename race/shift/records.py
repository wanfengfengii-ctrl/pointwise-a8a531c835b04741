import json
import sqlite3

from race.core import Problem, text
from race.course.catalog import CourseCatalog


class ShiftRecords:
    """Signed shift originals persisted by the timing service."""

    def __init__(self, db):
        self.db = db

    def initialize_schema(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS shift_records (
                request_id TEXT PRIMARY KEY,
                meeting_id TEXT NOT NULL,
                document TEXT NOT NULL
            )
        ''')

    def get_by_request(self, request_id):
        row = self.db.execute(
            'SELECT * FROM shift_records WHERE request_id = ?', (request_id,),
        ).fetchone()
        return json.loads(row['document']) if row is not None else None

    def save(self, document):
        try:
            self.db.execute(
                'INSERT INTO shift_records (request_id, meeting_id, document) VALUES (?, ?, ?)',
                (document['request_id'], document['meeting_id'],
                 json.dumps(document, ensure_ascii=False)),
            )
        except sqlite3.IntegrityError:
            # A concurrent first issue with the same request id won the insert.
            stored = self.get_by_request(document['request_id'])
            if stored is not None:
                return stored
            raise
        return document


def read_shift_record(records: ShiftRecords, catalog: CourseCatalog, meeting_id, request_id):
    meeting_id = text(meeting_id, 'meeting_id')
    request_id = text(request_id, 'request_id')
    if catalog.read_meeting(meeting_id) is None:
        raise Problem(404, 'meeting_not_found')
    document = records.get_by_request(request_id)
    if document is None:
        raise Problem(404, 'shift_record_not_found')
    if document['meeting_id'] != meeting_id:
        raise Problem(409, 'shift_request_conflict')
    return document

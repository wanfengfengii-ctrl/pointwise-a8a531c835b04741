from dataclasses import asdict, dataclass
import json

from race.core import integer, text
from race.finish.assembly import FinishPayload, assemble_finish
from race.finish.eligibility import check_finish_eligibility


@dataclass(frozen=True)
class FinishRecord:
    finish_id: int
    payload: FinishPayload

    def response(self):
        return {'status': 'finished', 'finish_id': self.finish_id, **asdict(self.payload)}

    @classmethod
    def from_row(cls, row):
        return cls(row['finish_id'], FinishPayload.from_dict(json.loads(row['payload'])))


class FinishRecords:
    def __init__(self, db):
        self.db = db

    def initialize_schema(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS finish_records (
                finish_id INTEGER PRIMARY KEY,
                meeting_id TEXT NOT NULL,
                entry_id INTEGER NOT NULL,
                payload TEXT NOT NULL,
                FOREIGN KEY (meeting_id, entry_id) REFERENCES entries(meeting_id, entry_id),
                UNIQUE (meeting_id, entry_id)
            )
        ''')

    def get_for_runner(self, meeting_id, entry_id):
        row = self.db.execute(
            'SELECT * FROM finish_records WHERE meeting_id = ? AND entry_id = ?', (meeting_id, entry_id),
        ).fetchone()
        return FinishRecord.from_row(row) if row is not None else None

    def issue_once(self, payload):
        self.db.execute('''
            INSERT INTO finish_records (meeting_id, entry_id, payload) VALUES (?, ?, ?)
            ON CONFLICT (meeting_id, entry_id) DO NOTHING
        ''', (payload.meeting_id, payload.entry_id, json.dumps(asdict(payload), ensure_ascii=False)))
        return self.get_for_runner(payload.meeting_id, payload.entry_id)

    def get_by_number(self, finish_id):
        row = self.db.execute('SELECT * FROM finish_records WHERE finish_id = ?', (finish_id,)).fetchone()
        return FinishRecord.from_row(row) if row is not None else None


def finish(catalog, entries, receipts, feed, results, records: FinishRecords, meeting_id, entry_id):
    meeting_id = text(meeting_id, 'meeting_id')
    entry_id = integer(entry_id, 'entry_id', 1)
    existing = records.get_for_runner(meeting_id, entry_id)
    if existing is not None:
        return existing
    eligibility = check_finish_eligibility(catalog, entries, receipts, feed, results, meeting_id, entry_id)
    return records.issue_once(assemble_finish(eligibility)) if eligibility.ready else None

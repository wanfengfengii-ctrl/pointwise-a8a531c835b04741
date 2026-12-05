from dataclasses import dataclass

from race.core import Problem, integer, text
from race.course.meeting import get_open_meeting


@dataclass(frozen=True)
class RunnerEntry:
    entry_id: int
    meeting_id: str
    runner_id: str


class EntryRegister:
    def __init__(self, db):
        self.db = db

    def initialize_schema(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS entries (
                entry_id INTEGER PRIMARY KEY,
                meeting_id TEXT NOT NULL REFERENCES meetings(meeting_id),
                runner_id TEXT NOT NULL,
                UNIQUE (meeting_id, runner_id),
                UNIQUE (meeting_id, entry_id)
            )
        ''')

    def create_entry(self, meeting_id, runner_id):
        self.db.execute(
            'INSERT INTO entries (meeting_id, runner_id) VALUES (?, ?) ON CONFLICT (meeting_id, runner_id) DO NOTHING',
            (meeting_id, runner_id),
        )
        row = self.db.execute(
            'SELECT * FROM entries WHERE meeting_id = ? AND runner_id = ?', (meeting_id, runner_id),
        ).fetchone()
        return RunnerEntry(**row)

    def read_entry(self, meeting_id, entry_id):
        entry_id = integer(entry_id, 'entry_id', 1)
        row = self.db.execute(
            'SELECT * FROM entries WHERE meeting_id = ? AND entry_id = ?', (meeting_id, entry_id),
        ).fetchone()
        if row is None:
            raise Problem(404, 'entry_not_found')
        return RunnerEntry(**row)


def enter(catalog, entries: EntryRegister, meeting_id, runner_id):
    meeting = get_open_meeting(catalog, meeting_id)
    runner = text(runner_id, 'runner_id')
    return entries.create_entry(meeting.meeting_id, runner)

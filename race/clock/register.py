from dataclasses import dataclass

from race.core import Problem, integer, text


@dataclass(frozen=True)
class ClockAction:
    meeting_id: str
    action_id: int
    request_id: str
    kind: str
    second: int


@dataclass(frozen=True)
class MeetingClock:
    meeting_id: str
    opening_tick: int
    sealed_before: int
    shift_records: bool = False


class ClockRegister:
    def __init__(self, db):
        self.db = db

    def initialize_schema(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS meeting_clocks (
                meeting_id TEXT PRIMARY KEY,
                opening_tick INTEGER NOT NULL,
                sealed_before INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS clock_actions (
                meeting_id TEXT NOT NULL REFERENCES meeting_clocks(meeting_id),
                action_id INTEGER NOT NULL,
                request_id TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('stop', 'resume')),
                second INTEGER NOT NULL CHECK (second >= 0),
                PRIMARY KEY (meeting_id, action_id),
                UNIQUE (meeting_id, request_id)
            );
            CREATE INDEX IF NOT EXISTS clock_action_seconds ON clock_actions(meeting_id, second);
            CREATE TABLE IF NOT EXISTS clock_coverage_originals (
                meeting_id TEXT NOT NULL REFERENCES meeting_clocks(meeting_id),
                through INTEGER NOT NULL,
                prefix_count INTEGER NOT NULL,
                PRIMARY KEY (meeting_id, through)
            );
        ''')
        columns = {row['name'] for row in self.db.execute('PRAGMA table_info(meeting_clocks)')}
        if 'shift_records' not in columns:
            self.db.execute('ALTER TABLE meeting_clocks ADD COLUMN shift_records INTEGER NOT NULL DEFAULT 0')

    def register_meeting_clock(self, meeting_id, opening_tick, shift_records=False):
        meeting_id = text(meeting_id, 'meeting_id')
        opening_tick = integer(opening_tick, 'opening_tick')
        shift_records = bool(shift_records)
        self.db.execute(
            'INSERT INTO meeting_clocks (meeting_id, opening_tick, shift_records) VALUES (?, ?, ?) '
            'ON CONFLICT (meeting_id) DO NOTHING',
            (meeting_id, opening_tick, int(shift_records)),
        )
        registered = self.read_meeting_clock(meeting_id)
        if registered.opening_tick != opening_tick or registered.shift_records != shift_records:
            raise Problem(409, 'meeting_clock_conflict')
        return registered

    def read_meeting_clock(self, meeting_id):
        row = self.db.execute('SELECT * FROM meeting_clocks WHERE meeting_id = ?', (meeting_id,)).fetchone()
        if row is None:
            raise Problem(404, 'meeting_clock_not_found')
        return MeetingClock(row['meeting_id'], row['opening_tick'], row['sealed_before'],
                            bool(row['shift_records']))

    def get_action_for_request(self, meeting_id, request_id):
        row = self.db.execute(
            'SELECT * FROM clock_actions WHERE meeting_id = ? AND request_id = ?', (meeting_id, request_id),
        ).fetchone()
        return ClockAction(**row) if row is not None else None

    def latest_action(self, meeting_id):
        row = self.db.execute(
            'SELECT * FROM clock_actions WHERE meeting_id = ? ORDER BY action_id DESC LIMIT 1', (meeting_id,),
        ).fetchone()
        return ClockAction(**row) if row is not None else None

    def append_action(self, action):
        self.db.execute(
            'INSERT INTO clock_actions (meeting_id, action_id, request_id, kind, second) VALUES (?, ?, ?, ?, ?)',
            (action.meeting_id, action.action_id, action.request_id, action.kind, action.second),
        )
        return action

    def read_actions(self, meeting_id):
        rows = self.db.execute('SELECT * FROM clock_actions WHERE meeting_id = ? ORDER BY action_id', (meeting_id,))
        return tuple(ClockAction(**row) for row in rows)

    def seal_before(self, meeting_id, through):
        self.db.execute(
            'UPDATE meeting_clocks SET sealed_before = MAX(sealed_before, ?) WHERE meeting_id = ?',
            (through, meeting_id),
        )
        row = self.db.execute(
            'SELECT COALESCE(MAX(action_id), 0) AS prefix_count FROM clock_actions '
            'WHERE meeting_id = ? AND second < ?',
            (meeting_id, through),
        ).fetchone()
        return row['prefix_count']

    def archive_coverage(self, meeting_id, through, prefix_count):
        self.db.execute('''
            INSERT INTO clock_coverage_originals (meeting_id, through, prefix_count) VALUES (?, ?, ?)
            ON CONFLICT (meeting_id, through) DO NOTHING
        ''', (meeting_id, through, prefix_count))

    def read_coverage_originals(self, meeting_id):
        rows = self.db.execute('''
            SELECT meeting_id, through, prefix_count FROM clock_coverage_originals
            WHERE meeting_id = ? ORDER BY through
        ''', (meeting_id,))
        return tuple(dict(row) for row in rows)

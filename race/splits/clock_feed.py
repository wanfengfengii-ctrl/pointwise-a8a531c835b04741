from dataclasses import asdict, dataclass

from race.clock.handoff import ClockCoverage, ClockNotice
from race.core import Problem


@dataclass(frozen=True)
class ReceivedClockAction(ClockNotice):
    @classmethod
    def from_row(cls, row):
        return cls(**row)


@dataclass(frozen=True)
class ConfirmedClockFacts:
    coverage: ClockCoverage
    actions: tuple[ReceivedClockAction, ...]


class ClockFeed:
    def __init__(self, db):
        self.db = db

    def initialize_schema(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS received_clock_actions (
                meeting_id TEXT NOT NULL REFERENCES meetings(meeting_id),
                action_id INTEGER NOT NULL,
                kind TEXT NOT NULL,
                second INTEGER NOT NULL,
                PRIMARY KEY (meeting_id, action_id)
            );
            CREATE TABLE IF NOT EXISTS received_clock_coverage (
                meeting_id TEXT NOT NULL REFERENCES meetings(meeting_id),
                through INTEGER NOT NULL,
                prefix_count INTEGER NOT NULL,
                PRIMARY KEY (meeting_id, through)
            );
        ''')

    def receive_action(self, notice: ClockNotice):
        action = ReceivedClockAction(**asdict(notice))
        key = (action.meeting_id, action.action_id)
        existing = self.db.execute(
            'SELECT * FROM received_clock_actions WHERE meeting_id = ? AND action_id = ?', key,
        ).fetchone()
        if existing is not None:
            if ReceivedClockAction.from_row(existing) != action:
                raise Problem(409, 'clock_notice_conflict')
            return action
        disagreeing_action = self.db.execute('''
            SELECT 1 FROM received_clock_actions WHERE meeting_id = ? AND
                ((action_id < ? AND second > ?) OR (action_id > ? AND second < ?)) LIMIT 1
        ''', (*key, action.second, action.action_id, action.second)).fetchone()
        disagreeing_coverage = self.db.execute('''
            SELECT 1 FROM received_clock_coverage WHERE meeting_id = ? AND
                ((prefix_count >= ? AND through <= ?) OR (prefix_count < ? AND through > ?)) LIMIT 1
        ''', (*key, action.second, action.action_id, action.second)).fetchone()
        if disagreeing_action is not None or disagreeing_coverage is not None:
            raise Problem(409, 'inconsistent_clock_notice')
        self.db.execute('INSERT INTO received_clock_actions VALUES (?, ?, ?, ?)', (*key, action.kind, action.second))
        return action

    def receive_coverage(self, coverage: ClockCoverage):
        meeting_id, through, count = coverage.meeting_id, coverage.through, coverage.prefix_count
        existing = self.db.execute(
            'SELECT prefix_count FROM received_clock_coverage WHERE meeting_id = ? AND through = ?',
            (meeting_id, through),
        ).fetchone()
        if existing is not None:
            if existing['prefix_count'] != count:
                raise Problem(409, 'clock_coverage_conflict')
            return coverage
        disagreeing_coverage = self.db.execute('''
            SELECT 1 FROM received_clock_coverage WHERE meeting_id = ? AND
                ((through < ? AND prefix_count > ?) OR (through > ? AND prefix_count < ?)) LIMIT 1
        ''', (meeting_id, through, count, through, count)).fetchone()
        disagreeing_action = self.db.execute('''
            SELECT 1 FROM received_clock_actions WHERE meeting_id = ? AND
                ((action_id <= ? AND second >= ?) OR (action_id > ? AND second < ?)) LIMIT 1
        ''', (meeting_id, count, through, count, through)).fetchone()
        if disagreeing_coverage is not None or disagreeing_action is not None:
            raise Problem(409, 'inconsistent_clock_coverage')
        self.db.execute('INSERT INTO received_clock_coverage VALUES (?, ?, ?)', (meeting_id, through, count))
        return coverage

    def read_confirmed_facts(self, meeting_id, end):
        row = self.db.execute('''
            SELECT * FROM received_clock_coverage WHERE meeting_id = ? AND through >= ? ORDER BY through LIMIT 1
        ''', (meeting_id, end)).fetchone()
        if row is None:
            return None
        coverage = ClockCoverage(**row)
        rows = self.db.execute('''
            SELECT * FROM received_clock_actions WHERE meeting_id = ? AND action_id <= ? ORDER BY action_id
        ''', (meeting_id, coverage.prefix_count))
        relevant = []
        for expected_id, row in enumerate(rows, 1):
            if row['action_id'] != expected_id:
                return None
            # Once a contiguous prefix reaches the endpoint, later seconds cannot overlap.
            if row['second'] >= end:
                return ConfirmedClockFacts(coverage, tuple(relevant))
            relevant.append(ReceivedClockAction.from_row(row))
        if len(relevant) != coverage.prefix_count:
            return None
        return ConfirmedClockFacts(coverage, tuple(relevant))

    def list_received_actions(self, meeting_id):
        rows = self.db.execute('''
            SELECT meeting_id, action_id, kind, second FROM received_clock_actions
            WHERE meeting_id = ? ORDER BY action_id
        ''', (meeting_id,))
        return tuple(ClockNotice(**row) for row in rows)

    def list_received_coverage(self, meeting_id):
        rows = self.db.execute('''
            SELECT meeting_id, through, prefix_count FROM received_clock_coverage
            WHERE meeting_id = ? ORDER BY through
        ''', (meeting_id,))
        return tuple(ClockCoverage(**row) for row in rows)

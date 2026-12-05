from dataclasses import dataclass
import json

from race.core import Problem, integer
from race.splits.clock_feed import ClockFeed
from race.splits.scoring import score_segment
from race.splits.segments import resolve_segment


@dataclass(frozen=True)
class SplitResult:
    meeting_id: str
    entry_id: int
    from_gate: str
    to_gate: str
    crossing_ids: tuple[int, ...]
    status: str = 'pending'
    seconds: int | None = None
    signoff_id: int | None = None
    clock_through: int | None = None
    clock_prefix_count: int | None = None
    clock_action_ids: tuple[int, ...] = ()

    @classmethod
    def from_row(cls, row):
        return cls(
            row['meeting_id'], row['entry_id'], row['from_gate'], row['to_gate'],
            (row['start_crossing_id'], row['end_crossing_id']), 'signed', row['seconds'], row['signoff_id'],
            row['clock_through'], row['clock_prefix_count'], tuple(json.loads(row['clock_action_ids'])),
        )


class SplitResults:
    def __init__(self, db):
        self.db = db

    def initialize_schema(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS split_results (
                signoff_id INTEGER PRIMARY KEY,
                meeting_id TEXT NOT NULL,
                entry_id INTEGER NOT NULL,
                from_gate TEXT NOT NULL,
                to_gate TEXT NOT NULL,
                start_crossing_id INTEGER NOT NULL REFERENCES crossings(crossing_id),
                end_crossing_id INTEGER NOT NULL REFERENCES crossings(crossing_id),
                seconds INTEGER NOT NULL CHECK (seconds >= 0),
                clock_through INTEGER,
                clock_prefix_count INTEGER,
                clock_action_ids TEXT NOT NULL,
                FOREIGN KEY (meeting_id, entry_id) REFERENCES entries(meeting_id, entry_id),
                UNIQUE (meeting_id, entry_id, from_gate, to_gate)
            )
        ''')

    def get_signed(self, meeting_id, entry_id, from_gate, to_gate):
        row = self.db.execute('''
            SELECT * FROM split_results WHERE meeting_id = ? AND entry_id = ? AND from_gate = ? AND to_gate = ?
        ''', (meeting_id, entry_id, from_gate, to_gate)).fetchone()
        return SplitResult.from_row(row) if row is not None else None

    def sign_once(self, segment, seconds, facts):
        through = facts.coverage.through if facts is not None else None
        count = facts.coverage.prefix_count if facts is not None else None
        ids = tuple(action.action_id for action in facts.actions) if facts is not None else ()
        key = (segment.meeting_id, segment.entry_id, segment.from_gate, segment.to_gate)
        self.db.execute('''
            INSERT INTO split_results (
                meeting_id, entry_id, from_gate, to_gate, start_crossing_id, end_crossing_id, seconds,
                clock_through, clock_prefix_count, clock_action_ids
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (meeting_id, entry_id, from_gate, to_gate) DO NOTHING
        ''', (*key, *segment.crossing_ids, seconds, through, count, json.dumps(ids)))
        return self.get_signed(*key)

    def read_by_number(self, signoff_id):
        row = self.db.execute(
            'SELECT * FROM split_results WHERE signoff_id = ?', (integer(signoff_id, 'signoff_id', 1),),
        ).fetchone()
        if row is None:
            raise Problem(404, 'signoff_not_found')
        return SplitResult.from_row(row)


def split(catalog, entries, receipts, feed: ClockFeed, results: SplitResults,
          meeting_id, entry_id, from_gate, to_gate):
    segment = resolve_segment(catalog, entries, receipts, meeting_id, entry_id, from_gate, to_gate)
    key = (segment.meeting_id, segment.entry_id, segment.from_gate, segment.to_gate)
    existing = results.get_signed(*key)
    if existing is not None:
        return existing
    pending = SplitResult(*key, segment.crossing_ids)
    if segment.start is None or segment.end is None:
        return pending
    if segment.start.second == segment.end.second:
        return results.sign_once(segment, score_segment(segment, ()), None)
    facts = feed.read_confirmed_facts(segment.meeting_id, segment.end.second)
    if facts is None:
        return pending
    return results.sign_once(segment, score_segment(segment, facts.actions), facts)

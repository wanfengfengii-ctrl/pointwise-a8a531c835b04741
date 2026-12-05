from dataclasses import dataclass


@dataclass(frozen=True)
class CrossingReceipt:
    crossing_id: int
    meeting_id: str
    entry_id: int
    request_id: str
    gate_id: str
    position: int
    second: int


class CrossingReceipts:
    def __init__(self, db):
        self.db = db

    def initialize_schema(self):
        self.db.execute('''
            CREATE TABLE IF NOT EXISTS crossings (
                crossing_id INTEGER PRIMARY KEY,
                meeting_id TEXT NOT NULL,
                entry_id INTEGER NOT NULL,
                request_id TEXT NOT NULL,
                gate_id TEXT NOT NULL,
                position INTEGER NOT NULL,
                second INTEGER NOT NULL CHECK (second >= 0),
                FOREIGN KEY (meeting_id, entry_id) REFERENCES entries(meeting_id, entry_id),
                FOREIGN KEY (meeting_id, gate_id) REFERENCES meeting_gates(meeting_id, gate_id),
                UNIQUE (meeting_id, request_id),
                UNIQUE (entry_id, position),
                UNIQUE (entry_id, gate_id)
            )
        ''')

    def find_by_request(self, meeting_id, request_id):
        row = self.db.execute(
            'SELECT * FROM crossings WHERE meeting_id = ? AND request_id = ?', (meeting_id, request_id),
        ).fetchone()
        return CrossingReceipt(**row) if row is not None else None

    def append(self, meeting_id, entry_id, request_id, gate, second):
        cursor = self.db.execute(
            'INSERT INTO crossings (meeting_id, entry_id, request_id, gate_id, position, second) VALUES (?, ?, ?, ?, ?, ?)',
            (meeting_id, entry_id, request_id, gate.gate_id, gate.position, second),
        )
        return CrossingReceipt(cursor.lastrowid, meeting_id, entry_id, request_id, gate.gate_id, gate.position, second)

    def read_progress(self, entry_id):
        row = self.db.execute(
            'SELECT * FROM crossings WHERE entry_id = ? ORDER BY position DESC LIMIT 1', (entry_id,),
        ).fetchone()
        return CrossingReceipt(**row) if row is not None else None

    def list_crossings(self, entry_id):
        rows = self.db.execute('SELECT * FROM crossings WHERE entry_id = ? ORDER BY position', (entry_id,))
        return tuple(CrossingReceipt(**row) for row in rows)

    def for_gate(self, entry_id, gate_id):
        row = self.db.execute(
            'SELECT * FROM crossings WHERE entry_id = ? AND gate_id = ?', (entry_id, gate_id),
        ).fetchone()
        return CrossingReceipt(**row) if row is not None else None

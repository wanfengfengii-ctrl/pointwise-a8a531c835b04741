class CourseCatalog:
    def __init__(self, db):
        self.db = db

    def initialize_schema(self):
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS routes (
                course_id TEXT PRIMARY KEY
            );
            CREATE TABLE IF NOT EXISTS route_gates (
                course_id TEXT NOT NULL REFERENCES routes(course_id),
                position INTEGER NOT NULL,
                gate_id TEXT NOT NULL,
                PRIMARY KEY (course_id, position),
                UNIQUE (course_id, gate_id)
            );
            CREATE TABLE IF NOT EXISTS meetings (
                meeting_id TEXT PRIMARY KEY,
                course_id TEXT NOT NULL REFERENCES routes(course_id),
                opening_tick INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS meeting_gates (
                meeting_id TEXT NOT NULL REFERENCES meetings(meeting_id),
                position INTEGER NOT NULL,
                gate_id TEXT NOT NULL,
                PRIMARY KEY (meeting_id, position),
                UNIQUE (meeting_id, gate_id)
            );
        ''')

    def insert_route(self, course_id, points):
        self.db.execute('INSERT INTO routes VALUES (?)', (course_id,))
        self.db.executemany(
            'INSERT INTO route_gates VALUES (?, ?, ?)',
            ((course_id, point.position, point.gate_id) for point in points),
        )

    def read_route(self, course_id):
        return self.db.execute(
            'SELECT gate_id, position FROM route_gates WHERE course_id = ? ORDER BY position',
            (course_id,),
        ).fetchall()

    def insert_meeting(self, meeting_id, course_id, opening_tick, points):
        self.db.execute('INSERT INTO meetings VALUES (?, ?, ?)', (meeting_id, course_id, opening_tick))
        self.db.executemany(
            'INSERT INTO meeting_gates VALUES (?, ?, ?)',
            ((meeting_id, point.position, point.gate_id) for point in points),
        )

    def read_meeting(self, meeting_id):
        meeting = self.db.execute('SELECT * FROM meetings WHERE meeting_id = ?', (meeting_id,)).fetchone()
        if meeting is None:
            return None
        points = self.db.execute(
            'SELECT gate_id, position FROM meeting_gates WHERE meeting_id = ? ORDER BY position',
            (meeting_id,),
        ).fetchall()
        return meeting, points

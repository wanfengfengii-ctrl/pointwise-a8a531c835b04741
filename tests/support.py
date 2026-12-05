from unittest import TestCase

from examples.http_day import TrainingDay


class HttpCase(TestCase):
    def setUp(self):
        self.day = self.enterContext(TrainingDay())

    def at(self, second):
        self.day.tick = self.opening + second

    def initialize(self):
        return self.day.send('POST', '/initialize', {})

    def course(self, course_id, gates, status=200):
        return self.day.send('POST', '/courses', {'course_id': course_id, 'gates': gates}, status=status)

    def open(self, course_id, meeting_id='meet', status=200, *, shift_records=None):
        meeting = self.day.send('POST', '/meetings', {'course_id': course_id, 'meeting_id': meeting_id}, status=status)
        if status == 200:
            registration = {key: meeting[key] for key in ('opening_tick', 'meeting_id')}
            if shift_records is not None:
                registration['shift_records'] = shift_records
            self.day.send('POST', '/clock/meetings', registration, referee=True)
            self.meeting_id, self.opening = meeting_id, meeting['opening_tick']
        return meeting

    def referee_meeting(self, meeting_id=None, status=200):
        return self.day.send('GET', '/clock/meetings', {'meeting_id': meeting_id or self.meeting_id},
                             referee=True, status=status)

    def referee_coverages(self, meeting_id=None, status=200):
        return self.day.send('GET', '/clock/coverage', {'meeting_id': meeting_id or self.meeting_id},
                             referee=True, status=status)

    def enter(self, runner_id='runner-lin', meeting_id=None, status=200):
        entry = self.day.send('POST', '/entries', {'meeting_id': meeting_id or self.meeting_id, 'runner_id': runner_id}, status=status)
        if status == 200:
            self.entry_id = entry['entry_id']
        return entry

    def prepare(self, gates=('Z', 'A'), *, meeting='meet', course='route', runner='runner-lin'):
        self.course(course, list(gates))
        opened = self.open(course, meeting)
        return opened, self.enter(runner)

    def participant(self):
        return {'meeting_id': self.meeting_id, 'entry_id': self.entry_id}

    def cross(self, gate, request_id, *, status=200, entry_id=None):
        arguments = {**self.participant(), 'gate_id': gate, 'request_id': request_id}
        if entry_id is not None:
            arguments['entry_id'] = entry_id
        return self.day.send('POST', '/crossings', arguments, status=status)

    def crossings(self):
        return self.day.send('GET', '/crossings', self.participant())

    def action(self, kind, request_id, status=200):
        return self.day.send('POST', '/clock/actions', {'meeting_id': self.meeting_id, 'kind': kind, 'request_id': request_id},
                             referee=True, status=status)

    def notices(self):
        return self.day.send('GET', '/clock/notices', {'meeting_id': self.meeting_id}, referee=True)

    def deliver(self, notice, status=200):
        return self.day.send('POST', '/clock/notices', notice, status=status)

    def coverage(self, through, *, deliver=True, status=200):
        result = self.day.send('POST', '/clock/coverage', {'meeting_id': self.meeting_id, 'through': through},
                               referee=True, status=status)
        if deliver and status == 200:
            self.deliver_coverage(result)
        return result

    def deliver_coverage(self, result, status=200):
        return self.day.send('POST', '/clock/coverage', result, status=status)

    def split(self, left='Z', right='A', status=200):
        return self.day.send('POST', '/splits', {**self.participant(), 'from_gate': left, 'to_gate': right}, status=status)

    def finish(self):
        return self.day.send('POST', '/finishes', self.participant())

    def get_finish(self, number, status=200):
        return self.day.send('GET', '/finishes', {'finish_id': number}, status=status)

    def assert_pending(self, value, ids):
        self.assertEqual(value['status'], 'pending')
        self.assertEqual(value['crossing_ids'], ids)
        self.assertIsNone(value['seconds'])
        self.assertIsNone(value['signoff_id'])

    def assert_signed(self, value, seconds, ids):
        self.assertEqual(value['status'], 'signed')
        self.assertEqual(value['seconds'], seconds)
        self.assertIs(type(value['seconds']), int)
        self.assertEqual(value['crossing_ids'], ids)
        self.assertIs(type(value['signoff_id']), int)

    def shift(self, request_id, *, meeting_id=None, status=200):
        data = {'meeting_id': meeting_id or self.meeting_id, 'request_id': request_id}
        return self.day.send('POST', '/shift-records', data, status=status)

    def get_shift(self, request_id, *, meeting_id=None, status=200):
        data = {'meeting_id': meeting_id or self.meeting_id, 'request_id': request_id}
        return self.day.send('GET', '/shift-records', data, status=status)

    def prepare_trial(self, gates=('Z', 'A'), *, meeting='meet', course='route', runner='runner-lin'):
        self.course(course, list(gates))
        opened = self.open(course, meeting, shift_records=True)
        self.assertEqual(self.referee_meeting(meeting),
                         {'meeting_id': meeting, 'opening_tick': opened['opening_tick'], 'shift_records': True})
        return opened, self.enter(runner)

    def assert_shift_lists(self, document, *, issued_notices, received_notices, owed_notices,
                           issued_coverages=(), received_coverages=(), owed_coverages=()):
        self.assertEqual(document['status'], 'signed')
        self.assertEqual([item['action_id'] for item in document['issued']['notices']], list(issued_notices))
        self.assertEqual([item['action_id'] for item in document['received']['notices']], list(received_notices))
        self.assertEqual([item['action_id'] for item in document['owed']['notices']], list(owed_notices))
        self.assertEqual([item['through'] for item in document['issued']['coverages']], list(issued_coverages))
        self.assertEqual([item['through'] for item in document['received']['coverages']], list(received_coverages))
        self.assertEqual([item['through'] for item in document['owed']['coverages']], list(owed_coverages))

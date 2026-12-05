from tests.support import HttpCase


class CourseTests(HttpCase):
    def test_repeatable_initialization(self):
        self.assertEqual(self.initialize(), {'added_courses': ['training', 'riverside']})
        original = self.open('training')
        entry = self.enter()
        self.at(10)
        first = self.cross('WEST', 'first')
        self.assertEqual(self.initialize(), {'added_courses': []})
        self.assertEqual(self.open('training'), original)
        self.assertEqual(self.enter(), entry)
        self.assertEqual(self.crossings(), [first])
        self.assertEqual(self.open('riverside', 'meet', 409)['error'], 'meeting_id_conflict')

    def test_seed_preserves_user_data(self):
        self.course('training', ['Z', 'A', 'M'])
        old = self.open('training', 'first')
        old_entry = self.enter()
        self.assertEqual(self.initialize(), {'added_courses': ['riverside']})
        self.assertEqual(self.initialize(), {'added_courses': []})
        again = self.open('training', 'first')
        self.assertEqual(again, old)
        self.assertEqual(self.enter(), old_entry)
        new = self.open('training', 'second')
        self.assertEqual(new['gates'], old['gates'])
        entry = self.enter()
        self.assertNotEqual(entry['entry_id'], old_entry['entry_id'])
        self.assertEqual(entry['meeting_id'], new['meeting_id'])
        self.assertEqual(self.cross('Z', 'first-z')['position'], 0)

    def test_frozen_gate_order(self):
        meeting, entry = self.prepare(('Z', 'A', 'M'))
        expected = [{'gate_id': 'Z', 'position': 0}, {'gate_id': 'A', 'position': 1}, {'gate_id': 'M', 'position': 2}]
        self.assertEqual(meeting['gates'], expected)
        self.assertEqual(entry['meeting_id'], meeting['meeting_id'])
        self.assertEqual(self.course('route', ['A', 'M', 'Z'], 409)['error'], 'course_id_conflict')
        self.day.reopen_timing()
        self.assertEqual(self.day.send('GET', '/meetings', {'meeting_id': 'meet'}), meeting)
        self.assertEqual(self.cross('Z', 'next')['position'], 0)

    def test_open_rejections(self):
        self.assertEqual(self.open('missing', status=404)['error'], 'course_not_found')
        self.assertEqual(self.enter(meeting_id='meet', status=404)['error'], 'meeting_not_found')
        self.assertEqual(self.day.send('GET', '/meetings', {'meeting_id': 'meet'}, status=404)['error'], 'meeting_not_found')

    def test_duplicate_and_invalid_gates(self):
        self.assertEqual(self.course('bad', ['A', 'A'], 400)['error'], 'duplicate_gate')
        self.assertEqual(self.course('short', ['A'], 400)['error'], 'invalid_gate_order')
        self.assertEqual(self.course('blank', ['A', ''], 400)['error'], 'invalid_gate_id')
        for rejected in ('bad', 'short', 'blank'):
            with self.subTest(course=rejected):
                self.assertEqual(self.open(rejected, status=404)['error'], 'course_not_found')

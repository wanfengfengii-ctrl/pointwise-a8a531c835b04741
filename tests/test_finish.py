from tests.support import HttpCase


class FinishTests(HttpCase):
    def test_all_segments_required(self):
        self.prepare(('Z', 'A', 'M'))
        self.assertEqual(self.finish(), {'status': 'pending', 'finish_id': None})
        self.at(10)
        first = self.cross('Z', 'first')
        self.at(20)
        middle = self.cross('A', 'middle')
        self.coverage(20)
        first_segment = self.split('Z', 'A')
        first_ids = [first['crossing_id'], middle['crossing_id']]
        self.assert_signed(first_segment, 10, first_ids)
        self.at(22)
        self.action('stop', 'hold')
        self.at(25)
        self.action('resume', 'continue')
        self.at(30)
        last = self.cross('M', 'last')
        stop, resume = self.notices()
        self.deliver(resume)
        self.coverage(30)
        last_ids = [middle['crossing_id'], last['crossing_id']]
        self.assert_pending(self.split('A', 'M'), last_ids)
        self.assertEqual(self.finish(), {'status': 'pending', 'finish_id': None})
        self.assertEqual(self.split('Z', 'A'), first_segment)
        self.deliver(stop)
        result = self.finish()
        self.assertEqual(result['status'], 'finished')
        self.assertIs(type(result['finish_id']), int)
        self.assertEqual(result['gates'], ['Z', 'A', 'M'])
        self.assertEqual(result['crossing_ids'], [*first_ids, last['crossing_id']])
        second_segment = self.split('A', 'M')
        self.assert_signed(second_segment, 7, last_ids)
        self.assertEqual(result['splits'], [
            {'from_gate': 'Z', 'to_gate': 'A', 'seconds': 10, 'crossing_ids': first_ids,
             'signoff_id': first_segment['signoff_id']},
            {'from_gate': 'A', 'to_gate': 'M', 'seconds': 7, 'crossing_ids': last_ids,
             'signoff_id': second_segment['signoff_id']},
        ])

    def test_unique_issue(self):
        self.prepare()
        self.at(10)
        self.cross('Z', 'first')
        self.at(20)
        self.cross('A', 'last')
        self.coverage(20)
        original = self.finish()
        self.assertEqual(original['status'], 'finished')
        self.assertIs(type(original['finish_id']), int)
        self.assertEqual([part['seconds'] for part in original['splits']], [10])
        self.assertEqual(self.finish(), original)
        self.day.reopen_timing()
        self.assertEqual(self.finish(), original)
        self.assertEqual(self.get_finish(original['finish_id']), original)

    def test_original_number_lookup(self):
        self.prepare()
        self.at(10)
        self.cross('Z', 'start')
        self.at(20)
        self.cross('A', 'end')
        self.coverage(20)
        old = self.finish()
        self.prepare(('WEST', 'FIELD'), meeting='other', course='other-route')
        self.at(3)
        self.cross('WEST', 'start')
        self.at(8)
        self.cross('FIELD', 'end')
        self.coverage(8)
        new = self.finish()
        self.assertEqual(old['runner_id'], new['runner_id'])
        self.assertNotEqual(old['finish_id'], new['finish_id'])
        self.assertNotEqual(old['splits'][0]['signoff_id'], new['splits'][0]['signoff_id'])
        self.assertEqual([old['splits'][0]['seconds'], new['splits'][0]['seconds']], [10, 5])
        self.day.reopen_timing()
        self.assertEqual(self.get_finish(old['finish_id']), old)
        self.assertEqual(self.get_finish(new['finish_id']), new)
        self.assertEqual(self.get_finish(99999, 404)['error'], 'finish_not_found')

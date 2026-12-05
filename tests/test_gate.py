from tests.support import HttpCase


class GateTests(HttpCase):
    def test_skipped_gate_keeps_progress(self):
        self.prepare(('Z', 'A', 'M'))
        self.at(10)
        self.assertEqual(self.cross('M', 'third', status=409)['error'], 'not_next_gate')
        self.assertEqual(self.crossings(), [])
        self.assertEqual(self.cross('Z', 'unknown', status=404, entry_id=999)['error'], 'entry_not_found')
        first = self.cross('Z', 'first')
        self.assertEqual((first['second'], first['position']), (10, 0))
        self.assertEqual(self.crossings(), [first])
        self.assertEqual(self.cross('Z', 'again', status=409)['error'], 'not_next_gate')

    def test_retry_after_restart(self):
        self.prepare()
        self.at(10)
        first = self.cross('Z', 'enter')
        self.at(12)
        self.action('stop', 'hold')
        stop, = self.notices()
        self.day.referee.close()
        self.at(15)
        last = self.cross('A', 'exit')
        self.assertEqual(last['second'], 15)
        self.day.reopen_timing()
        self.at(18)
        self.assertEqual(self.cross('A', 'exit'), last)
        self.assertEqual(self.cross('Z', 'exit', status=409)['error'], 'crossing_request_conflict')
        self.assertEqual(self.crossings(), [first, last])
        ids = [first['crossing_id'], last['crossing_id']]
        self.assert_pending(self.split(), ids)
        self.assertIsNone(self.finish()['finish_id'])
        self.day.reopen_referee()
        self.assertEqual(self.notices(), [stop])
        self.coverage(15)
        self.deliver(stop)
        self.assert_signed(self.split(), 2, ids)

    def test_open_pause_overlap(self):
        self.prepare()
        self.at(10)
        first = self.cross('Z', 'enter')
        self.at(12)
        self.action('stop', 'hold')
        self.at(15)
        last = self.cross('A', 'exit')
        stop, = self.notices()
        self.deliver(stop)
        self.coverage(15)
        ids = [first['crossing_id'], last['crossing_id']]
        result = self.split()
        self.assert_signed(result, 2, ids)
        self.assertEqual(self.finish()['splits'][0]['signoff_id'], result['signoff_id'])

    def test_crossing_second_regression_leaves_next_gate_available(self):
        self.prepare()
        self.at(10)
        first = self.cross('Z', 'enter')
        self.at(9)
        self.assertEqual(self.cross('Z', 'enter'), first)
        self.assertEqual(self.cross('A', 'exit', status=409)['error'], 'crossing_second_regressed')
        self.assertEqual(self.crossings(), [first])
        self.at(10)
        last = self.cross('A', 'exit')
        self.assert_signed(self.split(), 0, [first['crossing_id'], last['crossing_id']])

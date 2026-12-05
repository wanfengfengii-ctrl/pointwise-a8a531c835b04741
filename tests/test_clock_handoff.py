from tests.support import HttpCase


class ClockHandoffTests(HttpCase):
    def _start_with_resume(self, meeting, stop_second):
        self.prepare(meeting=meeting)
        self.at(10)
        first = self.cross('Z', 'in')
        self.at(stop_second)
        self.action('stop', 'stop')
        self.at(18)
        self.action('resume', 'resume')
        stop, resume = self.notices()
        self.deliver(resume)
        self.at(20)
        last = self.cross('A', 'out')
        return first, last, stop, resume

    def test_missing_fact_recovery(self):
        first, last, stop, _ = self._start_with_resume('meet', 12)
        ids = [first['crossing_id'], last['crossing_id']]
        self.assertEqual(self.crossings(), [first, last])
        self.coverage(20)
        self.assert_pending(self.split(), ids)
        self.assertEqual(self.finish(), {'status': 'pending', 'finish_id': None})
        self.deliver(stop)
        result = self.split()
        self.assert_signed(result, 4, ids)
        self.assertEqual(self.finish()['splits'][0]['signoff_id'], result['signoff_id'])

    def test_cutoff_ignores_later_undelivered_action(self):
        for meeting, stop_second, expected in (('first', 12, 4), ('second', 15, 7)):
            with self.subTest(meeting=meeting):
                first, last, stop, _ = self._start_with_resume(meeting, stop_second)
                ids = [first['crossing_id'], last['crossing_id']]
                self.assert_pending(self.split(), ids)
                self.assertIsNone(self.finish()['finish_id'])
                self.at(21)
                later = self.action('stop', 'later-stop')
                self.assertEqual(self.notices()[-1]['action_id'], later['action_id'])
                self.assertEqual(later['second'], 21)
                self.deliver(stop)
                self.assert_pending(self.split(), ids)
                self.assertEqual(self.coverage(20)['prefix_count'], 2)
                signed = self.split()
                self.assert_signed(signed, expected, ids)
                self.assertEqual(signed['clock_action_ids'], [1, 2])
                self.assertEqual(self.finish()['splits'][0]['seconds'], expected)

    def test_immutable_signature(self):
        first, last, stop, resume = self._start_with_resume('meet', 12)
        certificate = self.coverage(20)
        self.deliver(stop)
        signed = self.split()
        self.assert_signed(signed, 4, [first['crossing_id'], last['crossing_id']])
        original_finish = self.finish()
        self.day.reopen_timing()
        self.day.reopen_referee()
        self.assertEqual(self.deliver(resume), resume)
        self.assertEqual(self.deliver_coverage(certificate), certificate)
        self.assertEqual(self.deliver(stop), stop)
        self.assertEqual(self.deliver({**stop, 'second': 15}, status=409)['error'], 'clock_notice_conflict')
        invalid_certificate = {**certificate, 'prefix_count': 1}
        self.assertEqual(self.deliver_coverage(invalid_certificate, status=409)['error'], 'clock_coverage_conflict')
        self.assertEqual(self.split(), signed)
        self.assertEqual(self.day.send('GET', '/splits', {'signoff_id': signed['signoff_id']}), signed)
        self.assertEqual(self.finish(), original_finish)
        self.assertEqual(self.get_finish(original_finish['finish_id']), original_finish)

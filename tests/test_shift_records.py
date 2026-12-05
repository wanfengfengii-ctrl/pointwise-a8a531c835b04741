from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import ProxyHandler, Request, build_opener

from examples.http_day import running_server
from examples.shift_day import relay
from race.clock.source import RaceClock
from race.referee_http import make_referee_handler
from race.timing_http import make_timing_handler
from tests.support import HttpCase


class ShiftRecordsTests(HttpCase):
    def test_opening_flag_round_trip_and_normal_format(self):
        self.course('route', ['Z', 'A'])
        opened = self.open('route', 'plain')
        # A normal meeting keeps the original answer format on both opening paths.
        self.assertEqual(self.referee_meeting('plain'),
                         {'meeting_id': 'plain', 'opening_tick': opened['opening_tick']})
        self.course('trial-route', ['Z', 'A'])
        trial = self.day.send('POST', '/meetings',
                              {'course_id': 'trial-route', 'meeting_id': 'trial'})
        registration = {key: trial[key] for key in ('meeting_id', 'opening_tick')}
        self.day.send('POST', '/clock/meetings', {**registration, 'shift_records': True}, referee=True)
        self.assertEqual(self.referee_meeting('trial'),
                         {**registration, 'shift_records': True})
        # Re-sending the same parameters is an idempotent replay.
        self.day.send('POST', '/clock/meetings', {**registration, 'shift_records': True}, referee=True)
        # Changing the trial option or the opening tick conflicts.
        self.assertEqual(self.day.send('POST', '/clock/meetings', registration, referee=True, status=409)['error'],
                         'meeting_clock_conflict')
        self.assertEqual(
            self.day.send('POST', '/clock/meetings',
                          {**registration, 'opening_tick': trial['opening_tick'] + 1, 'shift_records': True},
                          referee=True, status=409)['error'],
            'meeting_clock_conflict')
        # An existing registration without the flag is treated as a normal meeting.
        self.assertEqual(
            self.day.send('POST', '/clock/meetings', {**registration, 'shift_records': False},
                          referee=True, status=409)['error'],
            'meeting_clock_conflict')
        self.assertEqual(
            self.day.send('POST', '/clock/meetings',
                          {'meeting_id': 'trial', 'opening_tick': trial['opening_tick'], 'shift_records': 'yes'},
                          referee=True, status=400)['error'],
            'invalid_shift_records')

    def test_issued_received_and_owed_lists_with_full_originals(self):
        self.prepare_trial(meeting='handoff')
        self.at(15)
        self.action('stop', '1')
        self.action('resume', '2')
        first, second = self.notices()
        # Timing desk only has action 1 in hand at the common cutoff.
        self.deliver(first)
        wide = self.coverage(15, deliver=False)
        self.at(16)
        self.action('stop', '3')
        first, second, third = self.notices()
        # A narrower cutoff is signed later; wider and narrower originals are both kept.
        narrow = self.coverage(12, deliver=False)
        self.deliver_coverage(wide)
        document = self.shift('shift-1')
        self.assertEqual(document['meeting_id'], 'handoff')
        self.assertEqual(document['request_id'], 'shift-1')
        self.assert_shift_lists(
            document,
            issued_notices=[1, 2, 3], received_notices=[1], owed_notices=[2, 3],
            issued_coverages=[12, 15], received_coverages=[15], owed_coverages=[12],
        )
        # Every listed item is the complete handoff original (the timing desk entry shape).
        notice_view = lambda action: {key: action[key] for key in
                                      ('meeting_id', 'action_id', 'kind', 'second')}
        self.assertEqual(document['issued']['notices'],
                         [notice_view(action) for action in (first, second, third)])
        self.assertEqual(document['received']['notices'], [notice_view(first)])
        self.assertEqual(document['owed']['notices'], [notice_view(second), notice_view(third)])
        self.assertEqual(document['issued']['coverages'], [narrow, wide])
        self.assertEqual(document['received']['coverages'], [wide])
        self.assertEqual(document['owed']['coverages'], [narrow])
        # The owed originals can be supplemented through the original entries.
        self.assertEqual(self.deliver(second), notice_view(second))
        self.assertEqual(self.deliver_coverage(narrow), narrow)
        follow_up = self.shift('shift-2')
        self.assert_shift_lists(
            follow_up,
            issued_notices=[1, 2, 3], received_notices=[1, 2], owed_notices=[3],
            issued_coverages=[12, 15], received_coverages=[12, 15], owed_coverages=[],
        )
        # The old record keeps showing the original gap; queries never advance anything.
        self.assertEqual(self.get_shift('shift-1'), document)
        # After the remaining notice is supplemented, a later record no longer lists it as owed.
        self.assertEqual(self.deliver(third), notice_view(third))
        settled = self.shift('shift-3')
        self.assert_shift_lists(
            settled,
            issued_notices=[1, 2, 3], received_notices=[1, 2, 3], owed_notices=[],
            issued_coverages=[12, 15], received_coverages=[12, 15], owed_coverages=[],
        )
        self.assertEqual(self.get_shift('shift-2'), follow_up)

    def test_empty_common_cutoff_is_valid(self):
        self.prepare_trial(meeting='quiet')
        document = self.shift('empty')
        self.assertEqual(document, {
            'status': 'signed',
            'meeting_id': 'quiet',
            'request_id': 'empty',
            'issued': {'notices': [], 'coverages': []},
            'received': {'notices': [], 'coverages': []},
            'owed': {'notices': [], 'coverages': []},
        })
        self.assertEqual(self.get_shift('empty'), document)

    def test_replay_same_parameters_and_restart_with_referee_stopped(self):
        self.prepare_trial(meeting='handoff')
        self.at(12)
        self.action('stop', '1')
        stop_notice, = self.notices()
        self.coverage(12, deliver=False)
        document = self.shift('shift-1')
        self.assertEqual(self.shift('shift-1'), document)
        # Reopen the timing desk, then stop the referee: signed copies remain queryable and re-issuable.
        self.day.reopen_timing()
        self.day.referee.close()
        self.assertEqual(self.get_shift('shift-1'), document)
        self.assertEqual(self.shift('shift-1'), document)
        # A new request cannot be proven while the referee is down.
        self.assertEqual(self.shift('shift-2', status=202), {'status': 'pending'})
        # GET on a never-signed number is still a 404 rather than a pending answer.
        self.assertEqual(self.get_shift('shift-2', status=404)['error'], 'shift_record_not_found')
        # Local work continues normally while the referee is unavailable.
        self.at(15)
        crossing = self.cross('Z', 'in')
        self.assertEqual(crossing['second'], 15)
        self.assertEqual(self.crossings(), [crossing])
        self.day.reopen_referee()
        self.assertEqual(self.notices(), [stop_notice])
        self.assertEqual(self.referee_coverages(), [
            {'meeting_id': 'handoff', 'through': 12, 'prefix_count': 0}])

    def test_normal_meeting_conflicts_but_ordinary_work_continues(self):
        self.prepare(meeting='plain')
        self.at(10)
        first = self.cross('Z', 'in')
        self.at(12)
        self.action('stop', 'stop')
        stop_notice, = self.notices()
        self.at(15)
        self.coverage(15)
        self.assertEqual(self.shift('x', status=409)['error'], 'shift_records_disabled')
        self.assertEqual(self.get_shift('x', status=404)['error'], 'shift_record_not_found')
        # Normal split and finish flows are untouched by the trial option.
        self.at(20)
        last = self.cross('A', 'out')
        self.deliver(stop_notice)
        self.coverage(20)
        signed = self.split()
        self.assert_signed(signed, 2, [first['crossing_id'], last['crossing_id']])
        self.assertEqual(self.finish()['status'], 'finished')

    def test_error_mapping(self):
        self.prepare_trial(meeting='handoff')
        # Invalid field shapes and values.
        self.assertEqual(self.day.send('POST', '/shift-records',
                                       {'meeting_id': 'handoff', 'request_id': 12}, status=400)['error'],
                         'invalid_request_id')
        self.assertEqual(self.day.send('POST', '/shift-records',
                                       {'meeting_id': ' h ', 'request_id': 'r'}, status=400)['error'],
                         'invalid_meeting_id')
        self.assertEqual(self.day.send('POST', '/shift-records',
                                       {'meeting_id': 'handoff'}, status=400)['error'], 'invalid_fields')
        # Unknown timing meeting.
        self.assertEqual(self.shift('r', meeting_id='ghost', status=404)['error'], 'meeting_not_found')
        self.assertEqual(self.get_shift('r', meeting_id='ghost', status=404)['error'], 'meeting_not_found')
        # A signed request id is bound to one timing meeting.
        document = self.shift('bound')
        self.assertEqual(self.shift('bound', meeting_id='other', status=404)['error'], 'meeting_not_found')
        self.course('other-route', ['Z', 'A'])
        self.open('other-route', 'other', shift_records=True)
        self.assertEqual(self.shift('bound', meeting_id='other', status=409)['error'],
                         'shift_request_conflict')
        self.assertEqual(self.get_shift('bound', meeting_id='handoff'), document)

    def test_timing_meeting_without_referee_registration_is_pending(self):
        self.course('route', ['Z', 'A'])
        self.day.send('POST', '/meetings', {'course_id': 'route', 'meeting_id': 'orphan'})
        self.assertEqual(self.shift('r', meeting_id='orphan', status=202), {'status': 'pending'})
        # Pending answers do not occupy the request id.
        self.day.send('POST', '/clock/meetings',
                      {'meeting_id': 'orphan', 'opening_tick': 1000, 'shift_records': True},
                      referee=True)
        document = self.shift('r', meeting_id='orphan')
        self.assertEqual(document['status'], 'signed')

    def test_coverage_originals_archived_only_for_trial_meetings(self):
        self.prepare(meeting='plain')
        self.at(10)
        plain = self.coverage(10, deliver=False)
        self.assertEqual(self.referee_coverages('plain'), [])
        self.prepare_trial(meeting='trial')
        self.at(10)
        first = self.coverage(10, deliver=False)
        self.at(12)
        second = self.coverage(12, deliver=False)
        # Same through replays the same original; wider and narrower cutoffs are both archived.
        self.assertEqual(self.coverage(10, deliver=False), first)
        self.assertEqual(self.referee_coverages('trial'), [
            {'meeting_id': 'trial', 'through': 10, 'prefix_count': first['prefix_count']},
            {'meeting_id': 'trial', 'through': 12, 'prefix_count': second['prefix_count']},
        ])
        self.assertEqual(plain['meeting_id'], 'plain')

    def test_reply_lost_after_commit_still_archives_original(self):
        self.prepare_trial(meeting='handoff')
        self.at(12)
        self.action('stop', '1')
        # The business commit happens before the HTTP reply; a lost response still keeps the original.
        with ThreadPoolExecutor(max_workers=1) as pool, relay(self.day.referee_url) as peer:
            proxy, hold_next = peer
            with hold_next('POST', '/clock/coverage', drop=True) as gate:
                lost = pool.submit(
                    post_json, proxy, 'POST', '/clock/coverage',
                    {'meeting_id': 'handoff', 'through': 12})
                self.assertTrue(gate.arrived.wait(5))
            with self.assertRaises(OSError):
                lost.result()
        archived = self.referee_coverages()
        self.assertEqual(archived, [{'meeting_id': 'handoff', 'through': 12, 'prefix_count': 0}])
        # Re-issuing the same cutoff replays the very same original object.
        self.assertEqual(self.coverage(12, deliver=False), archived[0])
        document = self.shift('shift-1')
        self.assert_shift_lists(document, issued_notices=[1], received_notices=[], owed_notices=[1],
                                issued_coverages=[12], received_coverages=[], owed_coverages=[12])

    def test_unreachable_referee_is_pending_and_local_work_continues(self):
        self.prepare_trial(meeting='handoff')
        self.day.referee.close()
        # Every cross-end failure mode maps to the same pending answer and never occupies a number.
        self.assertEqual(self.shift('shift-1', status=202), {'status': 'pending'})
        self.assertEqual(self.shift('shift-1', status=202), {'status': 'pending'})
        # Gate crossings, local clock receipts, signoffs and finishes keep working locally.
        self.at(10)
        first = self.cross('Z', 'in')
        self.at(12)
        stop_notice = {'meeting_id': 'handoff', 'action_id': 1, 'kind': 'stop', 'second': 12}
        self.assertEqual(self.deliver(stop_notice), stop_notice)
        resume_notice = {'meeting_id': 'handoff', 'action_id': 2, 'kind': 'resume', 'second': 14}
        self.deliver(resume_notice)
        self.deliver_coverage({'meeting_id': 'handoff', 'through': 20, 'prefix_count': 2})
        self.at(20)
        last = self.cross('A', 'out')
        signed = self.split()
        self.assert_signed(signed, 8, [first['crossing_id'], last['crossing_id']])
        self.assertEqual(self.finish()['status'], 'finished')
        # Referee-side stop/resume tables and cutoffs are independently usable once it is back.
        self.day.reopen_referee()
        self.at(21)
        self.action('stop', 'later')
        self.assertEqual([item['action_id'] for item in self.notices()], [1])
        self.assertEqual(self.coverage(21, deliver=False)['prefix_count'], 0)
        # The pending request id can now be signed for the first time.
        document = self.shift('shift-1')
        self.assertEqual(document['status'], 'signed')
        self.assertEqual(document['request_id'], 'shift-1')

    def test_referee_client_translates_failures(self):
        from race.shift.client import RefereeClient, RefereeUnavailable
        client = RefereeClient('http://127.0.0.1:1')  # Nothing listens here.
        with self.assertRaises(RefereeUnavailable):
            client.read_meeting('handoff')
        with self.assertRaises(RefereeUnavailable):
            client.snapshot('handoff')
        # Pointing the timing service at a dead referee yields the same pending answer.
        self.prepare_trial(meeting='handoff')
        self.day.reopen_timing_with_referee('http://127.0.0.1:1')
        try:
            self.assertEqual(self.shift('r', status=202), {'status': 'pending'})
        finally:
            self.day.reopen_timing()

    def test_stable_lists_always_allow_first_issue_under_concurrent_writes(self):
        with TemporaryDirectory(prefix='race-shift-') as directory:
            root = Path(directory)
            tick = root / 'tick'
            tick.write_text('1000', encoding='utf-8')
            clock = RaceClock(lambda: int(tick.read_text(encoding='utf-8')))
            with ExitStack() as stack:
                referee_url = stack.enter_context(running_server(
                    make_referee_handler(root / 'referee.sqlite', clock)))
                timing_url = stack.enter_context(running_server(
                    make_timing_handler(root / 'timing.sqlite', clock, referee_url=referee_url)))
                opener = build_opener(ProxyHandler({}))

                def post(url, path, payload):
                    request = Request(url + path, json_bytes(payload),
                                      {'Content-Type': 'application/json'}, method='POST')
                    with opener.open(request, timeout=8) as response:
                        return response.status, load_json(response)

                post(timing_url, '/courses', {'course_id': 'short', 'gates': ['Z', 'A']})
                _, opened = post(timing_url, '/meetings',
                                 {'meeting_id': 'handoff', 'course_id': 'short'})
                post(referee_url, '/clock/meetings',
                     {'meeting_id': 'handoff', 'opening_tick': opened['opening_tick'], 'shift_records': True})
                stop = True
                number = 0

                def keep_writing():
                    nonlocal number, stop
                    race_second = 10
                    while not stop:
                        number += 1
                        tick.write_text(str(1000 + race_second), encoding='utf-8')
                        kind = 'stop' if number % 2 else 'resume'
                        try:
                            post(referee_url, '/clock/actions',
                                 {'meeting_id': 'handoff', 'request_id': f'w-{number}', 'kind': kind})
                        except OSError:
                            return
                        race_second += 1

                writer = Thread(target=keep_writing)
                writer.start()
                try:
                    signed = 0
                    pending = 0
                    for index in range(12):
                        status, body = post(timing_url, '/shift-records',
                                            {'meeting_id': 'handoff', 'request_id': f'stable-{index}'})
                        self.assertIn(status, (200, 202))
                        if status == 200:
                            self.assertEqual(body['status'], 'signed')
                            signed += 1
                        else:
                            self.assertEqual(body, {'status': 'pending'})
                            pending += 1
                    self.assertGreater(signed, 0)
                finally:
                    stop = True
                    writer.join(timeout=5)

    def test_changing_snapshot_during_issue_returns_pending_then_succeeds(self):
        with TemporaryDirectory(prefix='race-shift-') as directory:
            root = Path(directory)
            tick = root / 'tick'
            tick.write_text('1000', encoding='utf-8')
            clock = RaceClock(lambda: int(tick.read_text(encoding='utf-8')))
            with ExitStack() as stack:
                referee_url = stack.enter_context(running_server(
                    make_referee_handler(root / 'referee.sqlite', clock)))
                peer = stack.enter_context(relay(referee_url))
                proxy, hold_next = peer
                timing_url = stack.enter_context(running_server(
                    make_timing_handler(root / 'timing.sqlite', clock, referee_url=proxy)))
                opener = build_opener(ProxyHandler({}))

                def post(url, path, payload):
                    request = Request(url + path, json_bytes(payload),
                                      {'Content-Type': 'application/json'}, method='POST')
                    with opener.open(request, timeout=8) as response:
                        return response.status, load_json(response)

                post(timing_url, '/courses', {'course_id': 'short', 'gates': ['Z', 'A']})
                status, opened = post(timing_url, '/meetings',
                                      {'meeting_id': 'handoff', 'course_id': 'short'})
                self.assertEqual(status, 200)
                post(referee_url, '/clock/meetings',
                     {'meeting_id': 'handoff', 'opening_tick': opened['opening_tick'], 'shift_records': True})
                tick.write_text('1012', encoding='utf-8')
                post(referee_url, '/clock/actions',
                     {'meeting_id': 'handoff', 'request_id': '1', 'kind': 'stop'})
                with ThreadPoolExecutor(max_workers=2) as pool:
                    with hold_next('GET', '/clock/notices') as gate:
                        attempt = pool.submit(
                            post, timing_url, '/shift-records',
                            {'meeting_id': 'handoff', 'request_id': 'shift-1'})
                        self.assertTrue(gate.arrived.wait(5))
                        # The referee list changes while the timing request is still waiting.
                        post(referee_url, '/clock/actions',
                             {'meeting_id': 'handoff', 'request_id': '2', 'kind': 'resume'})
                    status, body = attempt.result()
                self.assertEqual(status, 202)
                self.assertEqual(body, {'status': 'pending'})
                # Once both lists are stable, the same request id can still be signed (nothing was occupied).
                status, document = post(timing_url, '/shift-records',
                                        {'meeting_id': 'handoff', 'request_id': 'shift-1'})
                self.assertEqual(status, 200)
                self.assertEqual([item['action_id'] for item in document['issued']['notices']], [1, 2])


def json_bytes(payload):
    import json
    return json.dumps(payload).encode('utf-8')


def load_json(response):
    import json
    return json.load(response)


def post_json(url, method, path, payload):
    opener = build_opener(ProxyHandler({}))
    request = Request(url + path, json_bytes(payload),
                      {'Content-Type': 'application/json'}, method=method)
    with opener.open(request, timeout=8) as response:
        return response.status, load_json(response)

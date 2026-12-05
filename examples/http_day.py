from contextlib import ExitStack, contextmanager
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from race.clock.source import RaceClock
from race.referee_http import make_referee_handler
from race.timing_http import make_timing_handler


@contextmanager
def running_server(handler):
    with ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02}, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_port}'
        finally:
            server.shutdown()
            thread.join()


class TrainingDay:
    def __init__(self):
        self.tick = 1000
        self.clock = RaceClock(lambda: self.tick)
        self.timing = ExitStack()
        self.referee = ExitStack()
        self.opener = build_opener(ProxyHandler({}))

    def __enter__(self):
        with ExitStack() as setup:
            self.folder = Path(setup.enter_context(TemporaryDirectory(prefix='race-training-')))
            setup.enter_context(self.timing)
            setup.enter_context(self.referee)
            self.reopen_timing()
            self.reopen_referee()
            self.cleanup = setup.pop_all()
        return self

    def __exit__(self, *details):
        return self.cleanup.__exit__(*details)

    def reopen_timing(self, referee_url=None):
        self.timing.close()
        if referee_url is None:
            referee_url = getattr(self, 'referee_url', None)
        self.timing_url = self.timing.enter_context(running_server(
            make_timing_handler(self.folder / 'timing.sqlite', self.clock, referee_url=referee_url)))

    def reopen_timing_with_referee(self, referee_url):
        self.timing.close()
        self.timing_url = self.timing.enter_context(running_server(
            make_timing_handler(self.folder / 'timing.sqlite', self.clock, referee_url=referee_url)))

    def reopen_referee(self):
        self.referee.close()
        self.referee_url = self.referee.enter_context(running_server(make_referee_handler(self.folder / 'referee.sqlite', self.clock)))
        # Recreate the timing handler so it picks up the current referee base URL.
        self.reopen_timing()

    def send(self, method, path, data, *, referee=False, status=200):
        url = (self.referee_url if referee else self.timing_url) + path
        if method == 'GET':
            request = Request(url + '?' + urlencode(data))
        else:
            body = json.dumps(data).encode('utf-8')
            request = Request(url, body, {'Content-Type': 'application/json'}, method=method)
        try:
            response = self.opener.open(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            payload = json.load(response)
            if response.status != status:
                raise AssertionError(f'{method} {path}: expected HTTP {status}, got {response.status}: {payload!r}')
            return payload


def main():
    with TrainingDay() as day:
        day.send('POST', '/initialize', {})
        opened = day.send('POST', '/meetings', {'meeting_id': 'practice', 'course_id': 'riverside'})
        day.send('POST', '/clock/meetings', {key: opened[key] for key in ('meeting_id', 'opening_tick')}, referee=True)
        meeting = {'meeting_id': 'practice'}
        entry = day.send('POST', '/entries', {**meeting, 'runner_id': 'runner-lin'})
        participant = {**meeting, 'entry_id': entry['entry_id']}
        day.tick = 1010
        first = day.send('POST', '/crossings', {**participant, 'request_id': 'west-1', 'gate_id': 'Z'})
        day.tick = 1012
        day.send('POST', '/clock/actions', {**meeting, 'request_id': 'stop-1', 'kind': 'stop'}, referee=True)
        day.tick = 1018
        day.send('POST', '/clock/actions', {**meeting, 'request_id': 'resume-1', 'kind': 'resume'}, referee=True)
        stop, resume = day.send('GET', '/clock/notices', meeting, referee=True)
        day.send('POST', '/clock/notices', resume)
        day.tick = 1020
        last = day.send('POST', '/crossings', {**participant, 'request_id': 'east-1', 'gate_id': 'A'})
        coverage = day.send('POST', '/clock/coverage', {**meeting, 'through': 20}, referee=True)
        day.send('POST', '/clock/coverage', coverage)
        pair = {**participant, 'from_gate': 'Z', 'to_gate': 'A'}
        pending = day.send('POST', '/splits', pair)
        before = day.send('POST', '/finishes', participant)
        ids = [first['crossing_id'], last['crossing_id']]
        assert [first['second'], last['second']] == [10, 20]
        assert pending['crossing_ids'] == ids and pending['status'] == 'pending'
        assert pending['seconds'] is None and pending['signoff_id'] is None
        assert before == {'status': 'pending', 'finish_id': None}
        day.send('POST', '/clock/notices', stop)
        signed = day.send('POST', '/splits', pair)
        finish = day.send('POST', '/finishes', participant)
        stored = day.send('GET', '/finishes', {'finish_id': finish['finish_id']})
        assert signed['status'] == 'signed' and signed['seconds'] == 4
        assert signed['signoff_id'] is not None and signed['crossing_ids'] == ids
        assert stored == finish and stored['status'] == 'finished' and stored['gates'] == ['Z', 'A']
        assert stored['splits'] == [{'from_gate': 'Z', 'to_gate': 'A', 'seconds': 4,
                                     'crossing_ids': ids, 'signoff_id': signed['signoff_id']}]
        observation = {
            'case_id': 'v6',
            'input': {'crossing_seconds': [first['second'], last['second']],
                      'stop': stop['second'], 'resume': resume['second'], 'delivery': ['resume', 'coverage', 'stop']},
            'expected': {'before': 'pending', 'seconds': 4},
            'actual': {'before': pending['status'], 'seconds': signed['seconds']},
            'downstream_expected': {'before': 'pending', 'seconds': [4], 'same_signoff': True},
            'downstream_actual': {'before': before['status'], 'seconds': [part['seconds'] for part in stored['splits']],
                                  'same_signoff': stored['splits'][0]['signoff_id'] == signed['signoff_id']},
            'code_paths': ['race/clock/handoff.py', 'race/splits/clock_feed.py', 'race/splits/scoring.py',
                           'race/splits/results.py', 'race/finish/records.py'],
            'oracle': '20−10 is 10 gross seconds. The six integer seconds 12 through 17 are paused. The archived split must reference the original signoff.'
        }
        print('POINTWISE_SCENARIO ' + json.dumps(observation, ensure_ascii=False))


if __name__ == '__main__':
    main()

import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener


class RefereeUnavailable(Exception):
    """Raised when the referee service cannot answer with a usable snapshot."""


class RefereeClient:
    """Loopback HTTP view of the referee service used by the timing process."""

    def __init__(self, base_url, *, timeout=5):
        self.base_url = base_url
        self.timeout = timeout
        self.opener = build_opener(ProxyHandler({}))

    def _get(self, path, params):
        request = Request(self.base_url + path + '?' + urlencode(params))
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                if response.status != 200:
                    raise RefereeUnavailable(f'unexpected status {response.status}')
                return json.load(response)
        except HTTPError as error:
            if error.code == 404:
                return None
            raise RefereeUnavailable(f'status {error.code}') from error
        except (URLError, OSError, TimeoutError, ValueError) as error:
            raise RefereeUnavailable(str(error)) from error

    def read_meeting(self, meeting_id):
        registration = self._get('/clock/meetings', {'meeting_id': meeting_id})
        if registration is not None and not isinstance(registration, dict):
            raise RefereeUnavailable('malformed referee meeting')
        return registration

    def snapshot(self, meeting_id):
        notices = self._get('/clock/notices', {'meeting_id': meeting_id})
        coverages = self._get('/clock/coverage', {'meeting_id': meeting_id})
        if not isinstance(notices, list) or not isinstance(coverages, list):
            raise RefereeUnavailable('malformed referee snapshot')
        return {'notices': notices, 'coverages': coverages}

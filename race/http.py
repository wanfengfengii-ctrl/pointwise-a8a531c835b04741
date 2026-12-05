from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from urllib.parse import parse_qs, urlsplit

from race.core import Problem, Response


def fields(data, *names):
    if not isinstance(data, dict) or data.keys() != set(names):
        raise Problem(400, 'invalid_fields')
    return tuple(data[name] for name in names)


def numeric_query(value):
    if not value or not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise Problem(400, 'invalid_number')
    return int(value)


def make_handler(dispatch):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def do_GET(self):
            self._handle('GET')

        def do_POST(self):
            self._handle('POST')

        def _handle(self, method):
            try:
                try:
                    url = urlsplit(self.path)
                except ValueError as error:
                    raise Problem(400, 'invalid_target') from error
                if method == 'GET':
                    values = parse_qs(url.query, keep_blank_values=True)
                    if any(len(items) != 1 for items in values.values()):
                        raise Problem(400, 'repeated_query_field')
                    data = {name: items[0] for name, items in values.items()}
                else:
                    if url.query:
                        raise Problem(400, 'unexpected_query')
                    if self.headers.get_content_type() != 'application/json':
                        raise Problem(415, 'expected_json')
                    try:
                        size = int(self.headers.get('Content-Length', '0'))
                        if size <= 0:
                            raise ValueError('missing JSON body')
                        data = json.loads(self.rfile.read(size))
                    except (ValueError, UnicodeError) as error:
                        raise Problem(400, 'invalid_json') from error
                status, result = 200, dispatch(method, url.path, data)
            except Response as response:
                status, result = response.status, response.body
            except Problem as error:
                status, result = error.status, {'error': error.code}
            body = json.dumps(result, ensure_ascii=False, allow_nan=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def serve(handler, port):
    with ThreadingHTTPServer(('127.0.0.1', port), handler) as server:
        print(f'Listening on http://127.0.0.1:{server.server_port}', flush=True)
        server.serve_forever()

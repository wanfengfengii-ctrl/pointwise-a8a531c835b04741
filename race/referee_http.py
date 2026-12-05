import argparse
from dataclasses import asdict

from race.clock.control import clock_action
from race.clock.handoff import read_clock_notices, seal_clock_coverage
from race.clock.register import ClockRegister
from race.clock.source import RaceClock
from race.core import Problem, database
from race.http import fields, make_handler, serve


def make_referee_handler(db_path, clock=None):
    clock = clock if clock is not None else RaceClock()
    with database(db_path) as db:
        ClockRegister(db).initialize_schema()

    def dispatch(method, path, data):
        with database(db_path, write=method == 'POST') as db:
            register = ClockRegister(db)
            match method, path:
                case 'POST', '/clock/meetings':
                    meeting_id, opening = fields(data, 'meeting_id', 'opening_tick')
                    registered = register.register_meeting_clock(meeting_id, opening)
                    return {'meeting_id': registered.meeting_id, 'opening_tick': registered.opening_tick}
                case 'POST', '/clock/actions':
                    return asdict(clock_action(register, clock, *fields(data, 'meeting_id', 'request_id', 'kind')))
                case 'GET', '/clock/notices':
                    meeting_id, = fields(data, 'meeting_id')
                    return [asdict(notice) for notice in read_clock_notices(register, meeting_id)]
                case 'POST', '/clock/coverage':
                    return asdict(seal_clock_coverage(register, clock, *fields(data, 'meeting_id', 'through')))
                case _:
                    raise Problem(404, 'endpoint_not_found')

    return make_handler(dispatch)


def serve_referee(db_path, port=8766, *, clock=None):
    serve(make_referee_handler(db_path, clock), port)


def main():
    parser = argparse.ArgumentParser(description='Run the loopback race referee service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8766)
    args = parser.parse_args()
    serve_referee(args.db, args.port)


if __name__ == '__main__':
    main()

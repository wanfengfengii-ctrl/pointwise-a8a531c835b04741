import argparse
import os
from dataclasses import asdict
from pathlib import Path

from race.clock.handoff import ClockCoverage, ClockNotice
from race.clock.source import RaceClock
from race.core import Problem, database
from race.course.bootstrap import initialize_sample_courses
from race.course.catalog import CourseCatalog
from race.course.layout import create_course
from race.course.meeting import get_open_meeting, open_meeting
from race.finish.history import read_finish
from race.finish.records import FinishRecords, finish
from race.gate.crossings import cross
from race.gate.entries import EntryRegister, enter
from race.gate.receipts import CrossingReceipts
from race.http import fields, make_handler, numeric_query, serve
from race.shift.client import RefereeClient
from race.shift.records import ShiftRecords, read_shift_record
from race.shift.service import issue_shift_record
from race.splits.clock_feed import ClockFeed
from race.splits.results import SplitResults, split


DEFAULT_SAMPLE = Path(__file__).resolve().parents[1] / 'examples' / 'courses.json'


def make_timing_handler(db_path, clock=None, *, sample_path=DEFAULT_SAMPLE, referee_url=None):
    clock = clock if clock is not None else RaceClock()
    sample_path = Path(sample_path)
    if referee_url is None:
        referee_url = os.environ.get('POINTWISE_REFEREE_URL')
    with database(db_path) as db:
        for repository in (CourseCatalog, EntryRegister, CrossingReceipts, ClockFeed,
                           SplitResults, FinishRecords, ShiftRecords):
            repository(db).initialize_schema()

    def dispatch(method, path, data):
        with database(db_path, write=method == 'POST') as db:
            catalog, entries, receipts = CourseCatalog(db), EntryRegister(db), CrossingReceipts(db)
            feed, results, records = ClockFeed(db), SplitResults(db), FinishRecords(db)
            shift = ShiftRecords(db)
            match method, path:
                case 'POST', '/initialize':
                    fields(data)
                    return {'added_courses': initialize_sample_courses(catalog, sample_path)}
                case 'POST', '/courses':
                    return asdict(create_course(catalog, *fields(data, 'course_id', 'gates')))
                case 'POST', '/meetings':
                    meeting = open_meeting(catalog, clock, *fields(data, 'meeting_id', 'course_id'))
                    return {'status': 'open', **asdict(meeting)}
                case 'GET', '/meetings':
                    meeting = get_open_meeting(catalog, *fields(data, 'meeting_id'))
                    return {'status': 'open', **asdict(meeting)}
                case 'POST', '/entries':
                    return asdict(enter(catalog, entries, *fields(data, 'meeting_id', 'runner_id')))
                case 'POST', '/crossings':
                    params = fields(data, 'meeting_id', 'entry_id', 'request_id', 'gate_id')
                    return asdict(cross(catalog, entries, receipts, clock, *params))
                case 'GET', '/crossings':
                    meeting_id, number = fields(data, 'meeting_id', 'entry_id')
                    entry = entries.read_entry(meeting_id, numeric_query(number))
                    return [asdict(receipt) for receipt in receipts.list_crossings(entry.entry_id)]
                case 'POST', '/clock/notices':
                    notice = ClockNotice(*fields(data, 'meeting_id', 'action_id', 'kind', 'second'))
                    get_open_meeting(catalog, notice.meeting_id)
                    return asdict(feed.receive_action(notice))
                case 'POST', '/clock/coverage':
                    coverage = ClockCoverage(*fields(data, 'meeting_id', 'through', 'prefix_count'))
                    get_open_meeting(catalog, coverage.meeting_id)
                    return asdict(feed.receive_coverage(coverage))
                case 'POST', '/splits':
                    params = fields(data, 'meeting_id', 'entry_id', 'from_gate', 'to_gate')
                    return asdict(split(catalog, entries, receipts, feed, results, *params))
                case 'GET', '/splits':
                    number, = fields(data, 'signoff_id')
                    return asdict(results.read_by_number(numeric_query(number)))
                case 'POST', '/finishes':
                    params = fields(data, 'meeting_id', 'entry_id')
                    record = finish(catalog, entries, receipts, feed, results, records, *params)
                    return record.response() if record is not None else {'status': 'pending', 'finish_id': None}
                case 'GET', '/finishes':
                    number, = fields(data, 'finish_id')
                    return read_finish(records, numeric_query(number)).response()
                case 'POST', '/shift-records':
                    params = fields(data, 'meeting_id', 'request_id')
                    if referee_url is None:
                        raise Problem(503, 'referee_not_configured')
                    client = RefereeClient(referee_url)
                    return issue_shift_record(catalog, feed, shift, client, *params)
                case 'GET', '/shift-records':
                    return read_shift_record(shift, catalog, *fields(data, 'meeting_id', 'request_id'))
                case _:
                    raise Problem(404, 'endpoint_not_found')

    return make_handler(dispatch)


def serve_timing(db_path, port=8765, *, clock=None, sample_path=DEFAULT_SAMPLE, referee_url=None):
    serve(make_timing_handler(db_path, clock, sample_path=sample_path, referee_url=referee_url), port)


def main():
    parser = argparse.ArgumentParser(description='Run the loopback race timing service')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    serve_timing(args.db, args.port)


if __name__ == '__main__':
    main()


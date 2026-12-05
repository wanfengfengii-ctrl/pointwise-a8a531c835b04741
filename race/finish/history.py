from race.core import Problem, integer
from race.finish.records import FinishRecords


def read_finish(records: FinishRecords, finish_id):
    original = records.get_by_number(integer(finish_id, 'finish_id', 1))
    if original is None:
        raise Problem(404, 'finish_not_found')
    return original

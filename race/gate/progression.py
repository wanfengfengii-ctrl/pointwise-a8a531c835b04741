from race.core import Problem
from race.course.gates import GatePoint


def next_gate(points: tuple[GatePoint, ...], progress):
    position = 0 if progress is None else progress.position + 1
    return points[position] if position < len(points) else None


def require_next_gate(points, progress, gate_id):
    expected = next_gate(points, progress)
    if expected is None:
        raise Problem(409, 'all_gates_crossed')
    if expected.gate_id != gate_id:
        raise Problem(409, 'not_next_gate')
    return expected

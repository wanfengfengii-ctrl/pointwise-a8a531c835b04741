from dataclasses import dataclass

from race.core import Problem, text


@dataclass(frozen=True)
class GatePoint:
    gate_id: str
    position: int


def validate_gate_order(gate_ids):
    if not isinstance(gate_ids, (list, tuple)) or len(gate_ids) < 2:
        raise Problem(400, 'invalid_gate_order')
    points = tuple(GatePoint(text(gate_id, 'gate_id'), index) for index, gate_id in enumerate(gate_ids))
    if len({point.gate_id for point in points}) != len(points):
        raise Problem(400, 'duplicate_gate')
    return points


def adjacent_gate_pairs(points):
    return tuple((left.gate_id, right.gate_id) for left, right in zip(points, points[1:]))

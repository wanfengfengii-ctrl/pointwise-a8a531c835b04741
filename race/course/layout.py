from dataclasses import dataclass

from race.core import Problem, text
from race.course.catalog import CourseCatalog
from race.course.gates import GatePoint, validate_gate_order


@dataclass(frozen=True)
class CourseLayout:
    course_id: str
    gates: tuple[GatePoint, ...]


def create_course(catalog: CourseCatalog, course_id, gate_ids):
    course_id = text(course_id, 'course_id')
    points = validate_gate_order(gate_ids)
    existing = catalog.read_route(course_id)
    if existing:
        if tuple(GatePoint(**row) for row in existing) != points:
            raise Problem(409, 'course_id_conflict')
    else:
        catalog.insert_route(course_id, points)
    return CourseLayout(course_id, points)

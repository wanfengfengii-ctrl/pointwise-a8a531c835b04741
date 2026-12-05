import json

from race.course.catalog import CourseCatalog
from race.course.layout import create_course


def initialize_sample_courses(catalog: CourseCatalog, sample_path):
    with sample_path.open(encoding='utf-8') as stream:
        courses = json.load(stream)
    added = []
    for course in courses:
        course_id = course['course_id']
        if not catalog.read_route(course_id):
            create_course(catalog, course_id, course['gates'])
            added.append(course_id)
    return added

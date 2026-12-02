
from hypergolic.sessions import session_rows
from tests._factories import build_session
from tests.conftest import make_project
from tests.conftest import make_session as insert_session


def seed(sid="s1", parent_id=None, project_id="p1"):
    make_project(project_id, "Proj", f"/tmp/{project_id}")
    if parent_id and not session_rows.fetch(parent_id):
        insert_session(project_id, parent_id)
    insert_session(project_id, sid, parent_id=parent_id)


def make_session(sid="s1", parent_id=None):
    return build_session(sid=sid, project_id="p1", project_path="/tmp/p", parent_id=parent_id)

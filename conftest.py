import atexit
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

_env_file = Path(__file__).parent / ".env.testing"
if _env_file.exists():
    for _line in _env_file.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _key, _, _value = _line.partition("=")
            os.environ[_key.strip()] = _value.strip()

os.environ["PATH"] = os.pathsep.join(
    entry for entry in os.environ.get("PATH", "").split(os.pathsep) if entry != "/tools/bin"
)
for _var in (
    "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY", "GIT_PREFIX",
):
    os.environ.pop(_var, None)
for _var in (
    "HYPERGOLIC_DANGEROUSLY_AUTO_APPROVE", "HYPERGOLIC_DANGEROUSLY_AUTO_APPROVE_COMMANDS",
    "AWS_BEARER_TOKEN_BEDROCK",
):
    os.environ.pop(_var, None)

_test_home = Path(tempfile.mkdtemp(prefix="hypergolic-test-home-"))
atexit.register(shutil.rmtree, _test_home, ignore_errors=True)
(_test_home / ".gitconfig").write_text("[user]\n\tname = Test\n\temail = test@example.com\n[init]\n\tdefaultBranch = main\n")
os.environ.setdefault("DOCKER_CONFIG", str(Path.home() / ".docker"))
os.environ["HOME"] = str(_test_home)

_docker_spawns: list[str] = []
_popen_init = subprocess.Popen.__init__


def _forbid_docker_popen(self, args, *rest, **kwargs):
    argv = [args] if isinstance(args, (str, bytes, os.PathLike)) else list(args)
    program = os.fsdecode(argv[0]).split(maxsplit=1) if argv else []
    if program and Path(program[0]).name == "docker" and "PYTEST_CURRENT_TEST" in os.environ:
        _docker_spawns.append(" ".join(os.fsdecode(a) for a in argv))
        raise PermissionError("tests must not spawn docker")
    _popen_init(self, args, *rest, **kwargs)


subprocess.Popen.__init__ = _forbid_docker_popen

from tests.helpers.pg import ensure_test_database

ensure_test_database()

import threading
import traceback
from collections.abc import Generator
from contextlib import contextmanager
from unittest.mock import (
    AsyncMock,
    patch,
)

import pytest
from sqlalchemy import event
from sqlalchemy.engine import Engine
from starlette.testclient import TestClient

from hypergolic.api import app
from hypergolic.config.settings import settings
from hypergolic.db.engine import get_engine
from hypergolic.db.models import Base
from hypergolic.git import workspace_lifecycle
from hypergolic.harness.app.core import App
from hypergolic.harness.app.state import set_app
from hypergolic.sessions.usage import reset_session_usage
from tests._factories import build_app
from tests.conftest import make_project
from tests.helpers.tables import (
    FakeArtifactRows,
    FakeAuditRows,
    FakeEventRows,
    FakeInvocationRows,
    FakeMessageRows,
    FakeSessionRows,
    FakeWatchRows,
    FakeWorkflowRows,
    MemoryTables,
)

_schema_created = False
_db_touched = True
_db_opened_by: list[str] = []


@event.listens_for(Engine, "checkout")
def _mark_db_touched(*_):
    global _db_touched
    _db_touched = True
    root = str(Path(__file__).parent)
    frames = [f for f in traceback.extract_stack()[:-1] if f.filename.startswith(root) and "/.venv/" not in f.filename]
    _db_opened_by.append(" <- ".join(
        f"{Path(f.filename).name}:{f.lineno}" for f in reversed(frames[-5:])
    ))


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if item.get_closest_marker("db") and not item.get_closest_marker("timeout"):
            item.add_marker(pytest.mark.timeout(2))


@pytest.fixture(autouse=True)
def _clean_db(request):
    if "/hg_test_" not in settings.HYPERGOLIC_DATABASE_URL:
        raise RuntimeError(
            f"Tests must use a scratch hg_test_* database, got: "
            f"{settings.HYPERGOLIC_DATABASE_URL}."
        )
    global _schema_created, _db_touched
    db_test = request.node.get_closest_marker("db") is not None
    if db_test and _db_touched:
        engine = get_engine()
        if not _schema_created:
            Base.metadata.create_all(engine)
            _schema_created = True
        with engine.begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(table.delete())
        _db_touched = False
    _db_opened_by.clear()
    _docker_spawns.clear()
    yield
    if _docker_spawns:
        pytest.fail(
            "spawned docker; patch the call site (e.g. patch_docker()):\n  " + "\n  ".join(_docker_spawns),
            pytrace=False,
        )
    if not db_test and _db_opened_by:
        sites = "\n  ".join(dict.fromkeys(_db_opened_by))
        pytest.fail(
            "opened a DB connection without @pytest.mark.db; seed the in-memory "
            f"tables (session_rows, message_rows, ...) or patch the query:\n  {sites}",
            pytrace=False,
        )
    for thread in list(threading.enumerate()):
        if thread.name.startswith(("workspace-create-", "workspace-teardown-")):
            thread.join(timeout=5.0)


@pytest.fixture(scope="session", autouse=True)
def _forbid_real_sandbox_dir(tmp_path_factory):
    parent = tmp_path_factory.mktemp("forbidden")
    parent.chmod(0o500)
    with patch(
        "hypergolic.sandbox.tool.project_tool.GENERATED_SANDBOX_DIR",
        parent / "sandboxes",
    ):
        yield


@pytest.fixture(autouse=True)
def _fresh_app():
    reset_session_usage()
    set_app(App())
    yield
    reset_session_usage()
    set_app(App())


@pytest.fixture
def sample_app():
    return build_app()


@pytest.fixture
def broadcast():
    return AsyncMock()


@pytest.fixture(autouse=True)
def _no_background_sandbox_work(monkeypatch):
    monkeypatch.setattr(
        "hypergolic.sessions.operations.schedule_reap", lambda *a, **k: None
    )


@pytest.fixture
def seed_project(monkeypatch):
    project_dir = "/nonexistent/seed_project"
    wt_root = "/nonexistent/seed_project_workspaces"
    monkeypatch.setattr("hypergolic.git.workspace.workspaces_root", lambda: Path(wt_root))

    def noop_schedule(*, session_id, **_):
        workspace_lifecycle._get_or_create_event(session_id)
        workspace_lifecycle.set_workspace_status(session_id, "ready")
        workspace_lifecycle._signal_ready(session_id)
        thread = threading.Thread(target=lambda: None)
        thread.start()
        thread.join()
        return thread

    monkeypatch.setattr(
        "hypergolic.sessions.operations.schedule_create_and_seed",
        noop_schedule,
    )


    make_project("proj-1", "TestProject", project_dir)
    return "proj-1"


@pytest.fixture(autouse=True)
def _memory_tables(request, monkeypatch) -> MemoryTables | None:
    if request.node.get_closest_marker("db"):
        return None
    tables = MemoryTables()
    tables.install(monkeypatch)
    return tables


@pytest.fixture
def session_rows(_memory_tables: MemoryTables) -> FakeSessionRows:
    return _memory_tables.sessions


@pytest.fixture
def message_rows(_memory_tables: MemoryTables) -> FakeMessageRows:
    return _memory_tables.messages


@pytest.fixture
def workflow_rows(_memory_tables: MemoryTables) -> FakeWorkflowRows:
    return _memory_tables.workflows


@pytest.fixture
def artifact_rows(_memory_tables: MemoryTables) -> FakeArtifactRows:
    return _memory_tables.artifacts


@pytest.fixture
def audit_rows(_memory_tables: MemoryTables) -> FakeAuditRows:
    return _memory_tables.audit


@pytest.fixture
def invocation_rows(_memory_tables: MemoryTables) -> FakeInvocationRows:
    return _memory_tables.invocations


@pytest.fixture
def watch_rows(_memory_tables: MemoryTables) -> FakeWatchRows:
    return _memory_tables.watches


@pytest.fixture
def event_rows(_memory_tables: MemoryTables) -> FakeEventRows:
    return _memory_tables.events


@pytest.fixture(autouse=True)
def _no_host_harness_repo():
    with patch("hypergolic.api.ensure_harness_repo"):
        yield


@contextmanager
def _client_without_startup() -> Generator[TestClient]:
    with (
        patch("hypergolic.api._startup_steps", AsyncMock()),
        patch("hypergolic.api.run_startup_maintenance", AsyncMock()),
        patch("hypergolic.api.run_watcher_poller", AsyncMock()),
        TestClient(app) as client,
    ):
        yield client


@pytest.fixture
def api_client():
    with patch("hypergolic.api.verify_token", return_value=True), _client_without_startup() as client:
        client.cookies.set("h_token", "test-token")
        yield client


@pytest.fixture
def unauth_client():
    with _client_without_startup() as client:
        yield client

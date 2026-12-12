from hypergolic.db.utils import to_iso_utc
from hypergolic.harness.app.state import get_app
from hypergolic.projects.schemas import ProjectResponse
from hypergolic.sessions.usage import get_session_usage, order_by_default_and_usage


def list_all_projects() -> list[ProjectResponse]:
    app = get_app()
    usage = get_session_usage()
    ordered = order_by_default_and_usage(
        app.projects,
        lambda p: p.id,
        getattr(app, "default_project", None),
        usage.projects,
    )
    return [
        ProjectResponse(
            id=p.id,
            name=p.name,
            path=p.path,
            last_session_at=(
                to_iso_utc(usage.last_session_at[p.id])
                if usage.last_session_at.get(p.id)
                else None
            ),
        )
        for p in ordered
    ]


def project_name(project_id: str) -> str:
    try:
        return get_app().get_project(project_id).name
    except KeyError:
        return project_id

from fastapi import APIRouter, HTTPException, Query, status

from syfu.api.routers._common import (
    DeleteRequest,
    MessageResponse,
    add_point_routes,
    loads,
    new_prompt_id,
)
from syfu.schemas.project import ProjectSchema, UpdateProjectSchema
from syfu.tools.points import (
    add_project_points,
    delete_project_points,
    get_project_points,
    update_project_points,
)
from syfu.tools.projects import (
    create_projects,
    delete_projects,
    get_project_by_id,
    get_projects,
    get_projects_by_title,
    update_projects,
)

projects_router = APIRouter(prefix="/projects", tags=["projects"])


@projects_router.get("")
def list_projects():
    """Get all projects with their points (delegates to the `get_projects` tool)."""
    return loads(get_projects.func(prompt_id=new_prompt_id()))


@projects_router.get("/search")
def search_projects(title: list[str] = Query(...)):
    """Search projects by title (delegates to the `get_projects_by_title` tool)."""
    return loads(get_projects_by_title.func(title, prompt_id=new_prompt_id()))


@projects_router.get("/{project_id}")
def get_project(project_id: str):
    """Get a single project by ID (delegates to the `get_project_by_id` tool)."""
    result = loads(get_project_by_id.func(project_id, prompt_id=new_prompt_id()))
    if not result or isinstance(result, str):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project with id {project_id} not found",
        )
    return result


@projects_router.post("", status_code=status.HTTP_201_CREATED)
def create_new_projects(payload: ProjectSchema):
    """Create projects, optionally with nested `points` (delegates to `create_projects`)."""
    return loads(create_projects.func(payload.projects, prompt_id=new_prompt_id()))


@projects_router.patch("")
def update_existing_projects(payload: list[UpdateProjectSchema]):
    """Update existing projects (delegates to the `update_projects` tool)."""
    return MessageResponse(
        message=loads(update_projects.func(payload, prompt_id=new_prompt_id()))
    )


@projects_router.delete("")
def delete_projects_by_ids(payload: DeleteRequest):
    """Delete projects (and their points) by IDs (delegates to `delete_projects`)."""
    return MessageResponse(
        message=loads(delete_projects.func(payload.ids, prompt_id=new_prompt_id()))
    )


add_point_routes(
    projects_router,
    "project",
    get_project_points,
    add_project_points,
    update_project_points,
    delete_project_points,
)

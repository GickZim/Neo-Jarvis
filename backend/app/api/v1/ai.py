import json
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.orchestrator import check_rate_limit, run_assistant
from app.ai.research import run_research
from app.dependencies import current_user, get_db, require_permission
from app.errors import ApiError
from app.models import AgentRun, AgentStep, BusinessWorkspace, User
from app.schemas.ai import AiRunRequest, ResearchRun
from app.services import workspaces

router = APIRouter(prefix="/workspaces/{workspace_id}/ai/runs", tags=["ai"])


def _run_data(run: AgentRun) -> dict:
    data = {
        "id": str(run.id),
        "status": run.status,
        "answer": run.result_text,
        "error_code": run.error_code,
        "model": run.model_name,
        "token_usage": run.token_usage,
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }
    if run.agent_type == "research" and run.status == "succeeded":
        data["answer"], data["candidates"] = None, json.loads(run.result_text)
    return data


def _find_run(db: Session, workspace: BusinessWorkspace, run_id: UUID) -> AgentRun:
    run = db.scalar(
        select(AgentRun).where(AgentRun.id == run_id, AgentRun.workspace_id == workspace.id)
    )
    if run is None:
        raise ApiError(404, "not_found", "Run not found.")
    return run


@router.post("")
def start_run(
    body: AiRunRequest,
    request: Request,
    workspace: BusinessWorkspace = Depends(require_permission("agent.run")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    if isinstance(body, ResearchRun):
        # Research spends search credits, so it also needs permission to add prospects.
        workspaces.require_access(
            db, user, workspace.id, "prospect.create", request.state.request_id
        )
        search = request.app.state.search_provider
        if search is None:
            raise ApiError(
                503, "search_not_configured", "Set TAVILY_API_KEY in .env and restart the server."
            )
        check_rate_limit(db, user.id)
        run = run_research(db, search, workspace, user, body.input, request.state.request_id)
        return {"data": _run_data(run)}

    provider = request.app.state.ai_provider
    if provider is None:
        raise ApiError(503, "ai_not_configured", "Set AI_API_KEY in .env and restart the server.")
    run, results = run_assistant(
        db, provider, workspace, user, body.input.message, request.state.request_id
    )
    # tool_results comes straight from the backend, so it can be checked against the answer.
    return {"data": {**_run_data(run), "tool_results": results}}


@router.get("/{run_id}")
def read_run(
    run_id: UUID,
    workspace: BusinessWorkspace = Depends(require_permission("agent.read")),
    db: Session = Depends(get_db),
) -> dict:
    return {"data": _run_data(_find_run(db, workspace, run_id))}


@router.get("/{run_id}/steps")
def read_steps(
    run_id: UUID,
    workspace: BusinessWorkspace = Depends(require_permission("agent.read")),
    db: Session = Depends(get_db),
) -> dict:
    run = _find_run(db, workspace, run_id)
    steps = db.scalars(
        select(AgentStep).where(AgentStep.agent_run_id == run.id).order_by(AgentStep.step_number)
    )
    return {
        "data": [
            {"step_number": s.step_number, "type": s.step_type, "summary": s.summary, "status": s.status}
            for s in steps
        ]
    }

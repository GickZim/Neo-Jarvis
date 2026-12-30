from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dependencies import current_user, get_db, require_permission
from app.models import (
    BusinessWorkspace, LeadActivity, LeadSource, Prospect, ProspectContact, User,
)
from app.schemas.crm import (
    ActivityCreate, ContactCreate, ProspectCreate, ProspectUpdate, StageChange,
)
from app.services import crm

router = APIRouter(prefix="/workspaces/{workspace_id}", tags=["crm"])


def _data(db: Session, p: Prospect) -> dict:
    stage = next(s for s in crm.stages(db, p.workspace_id) if s.id == p.pipeline_stage_id)
    return {
        "id": str(p.id),
        "workspace_id": str(p.workspace_id),
        "company_name": p.company_name,
        "website": p.website,
        "email": p.email,
        "phone": p.phone,
        "industry": p.industry,
        "city": p.city,
        "country": p.country,
        "notes": p.notes,
        "verification_status": p.verification_status,
        "assessment": p.assessment,
        "qualification_score": p.qualification_score,
        "score_breakdown": p.score_breakdown,
        "pipeline_stage": {"id": str(stage.id), "name": stage.name},
        "status": p.status,
        "created_at": p.created_at.isoformat(),
    }


def _contact_data(c: ProspectContact) -> dict:
    fields = ("full_name", "role_title", "email", "phone", "preferred_channel",
              "verification_status", "consent_status")
    return {"id": str(c.id), **{f: getattr(c, f) for f in fields}}


@router.get("/pipeline-stages")
def pipeline_stages(
    workspace: BusinessWorkspace = Depends(require_permission("prospect.read")),
    db: Session = Depends(get_db),
) -> dict:
    return {
        "data": [
            {"id": str(s.id), "name": s.name, "is_terminal": s.is_terminal}
            for s in crm.stages(db, workspace.id)
        ]
    }


@router.get("/prospects")
def list_prospects(
    q: str | None = Query(None, max_length=200),
    city: str | None = Query(None, max_length=100),
    stage_id: UUID | None = None,
    min_score: int | None = Query(None, ge=0, le=100),
    status: str = Query("active", pattern="^(active|archived)$"),
    limit: int = Query(25, ge=1, le=100),
    cursor: UUID | None = None,
    workspace: BusinessWorkspace = Depends(require_permission("prospect.read")),
    db: Session = Depends(get_db),
) -> dict:
    rows = crm.search(
        db, workspace.id, query=q, city=city, stage_id=stage_id, min_score=min_score,
        status=status, limit=limit + 1, after=cursor,
    )
    page, has_more = rows[:limit], len(rows) > limit
    return {
        "data": [_data(db, p) for p in page],
        "pagination": {
            "next_cursor": str(page[-1].id) if has_more else None,
            "has_more": has_more,
            "limit": limit,
        },
    }


@router.post("/prospects", status_code=201)
def create_prospect(
    body: ProspectCreate,
    request: Request,
    workspace: BusinessWorkspace = Depends(require_permission("prospect.create")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    prospect = crm.create(db, workspace, body, user.id, request.state.request_id)
    return {"data": _data(db, prospect)}


@router.get("/prospects/{prospect_id}")
def read_prospect(
    prospect_id: UUID,
    workspace: BusinessWorkspace = Depends(require_permission("prospect.read")),
    db: Session = Depends(get_db),
) -> dict:
    p = crm.find(db, workspace.id, prospect_id)
    source = db.get(LeadSource, p.source_id)
    contacts = db.scalars(select(ProspectContact).where(ProspectContact.prospect_id == p.id))
    activities = db.scalars(
        select(LeadActivity)
        .where(LeadActivity.prospect_id == p.id)
        .order_by(LeadActivity.occurred_at.desc())
        .limit(50)
    )
    return {
        "data": {
            **_data(db, p),
            "source": {
                "type": source.source_type, "name": source.source_name, "url": source.source_url,
                "discovered_at": source.discovered_at.isoformat(),
            },
            "contacts": [_contact_data(c) for c in contacts],
            "activities": [
                {"type": a.activity_type, "summary": a.summary,
                 "occurred_at": a.occurred_at.isoformat()}
                for a in activities
            ],
            "possible_duplicates": crm.possible_duplicates(
                db, workspace.id, name=p.company_name, city=p.city, website=p.website,
                email=p.email, phone=p.phone, exclude=p.id,
            ),
        }
    }


@router.patch("/prospects/{prospect_id}")
def update_prospect(
    prospect_id: UUID,
    body: ProspectUpdate,
    request: Request,
    workspace: BusinessWorkspace = Depends(require_permission("prospect.update")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    prospect = crm.find(db, workspace.id, prospect_id)
    crm.update(db, prospect, body, user.id, request.state.request_id)
    return {"data": _data(db, prospect)}


@router.patch("/prospects/{prospect_id}/stage")
def change_stage(
    prospect_id: UUID,
    body: StageChange,
    request: Request,
    workspace: BusinessWorkspace = Depends(require_permission("prospect.update")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    prospect = crm.find(db, workspace.id, prospect_id)
    crm.move_stage(db, prospect, body.stage_id, user.id, request.state.request_id)
    return {"data": _data(db, prospect)}


@router.post("/prospects/{prospect_id}/contacts", status_code=201)
def create_contact(
    prospect_id: UUID,
    body: ContactCreate,
    request: Request,
    workspace: BusinessWorkspace = Depends(require_permission("contact.create")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    prospect = crm.find(db, workspace.id, prospect_id)
    contact = crm.add_contact(db, prospect, body, user.id, request.state.request_id)
    return {"data": _contact_data(contact)}


@router.post("/prospects/{prospect_id}/activities", status_code=201)
def create_activity(
    prospect_id: UUID,
    body: ActivityCreate,
    request: Request,
    workspace: BusinessWorkspace = Depends(require_permission("activity.create")),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
) -> dict:
    prospect = crm.find(db, workspace.id, prospect_id)
    crm.add_activity(db, prospect, body, user.id, request.state.request_id)
    return {"data": {"recorded": True}}

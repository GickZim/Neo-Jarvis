from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.errors import ApiError
from app.models import (
    BusinessSetting, BusinessWorkspace, LeadActivity, LeadSource, PipelineStage, Prospect,
    ProspectContact,
)
from app.schemas.crm import ActivityCreate, ContactCreate, ProspectCreate, ProspectUpdate
from app.services import audit, scoring
from app.services.duplicates import name_key, phone_key, website_key

# Lead statuses from the SRS. "Archived" is a record status, not a stage.
DEFAULT_STAGES = (
    "Discovered", "Researching", "Qualified", "Ready for outreach", "Contacted", "Responded",
    "Interested", "Negotiating", "Converted", "Not interested", "Unreachable",
)
TERMINAL = {"Converted", "Not interested", "Unreachable"}


def stages(db: Session, workspace_id: UUID) -> list[PipelineStage]:
    query = (
        select(PipelineStage)
        .where(PipelineStage.workspace_id == workspace_id)
        .order_by(PipelineStage.sort_order)
    )
    found = list(db.scalars(query))
    if not found:
        db.add_all(
            PipelineStage(
                workspace_id=workspace_id, name=name, sort_order=i, is_terminal=name in TERMINAL
            )
            for i, name in enumerate(DEFAULT_STAGES, 1)
        )
        db.commit()
        found = list(db.scalars(query))
    return found


def find(db: Session, workspace_id: UUID, prospect_id: UUID) -> Prospect:
    """The only way to load one prospect: always scoped to the workspace."""
    prospect = db.scalar(
        select(Prospect).where(Prospect.id == prospect_id, Prospect.workspace_id == workspace_id)
    )
    if prospect is None:
        raise ApiError(404, "not_found", "Prospect not found.")
    return prospect


def possible_duplicates(
    db: Session, workspace_id: UUID, *, name: str, city: str | None, website: str | None,
    email: str | None, phone: str | None, exclude: UUID | None = None,
) -> list[dict]:
    key, site, number = name_key(name), website_key(website), phone_key(phone)
    matches = []
    # A full scan of one business's prospects is fine at this size.
    for other in db.scalars(select(Prospect).where(Prospect.workspace_id == workspace_id)):
        if other.id == exclude:
            continue
        reasons = []
        if site and other.website_key == site:
            reasons.append("same website")
        other_city = (other.city or "").casefold()
        if other.name_key == key and (not city or not other_city or other_city == city.casefold()):
            reasons.append("same name")
        if email and (other.email or "").casefold() == email.casefold():
            reasons.append("same email")
        if number and phone_key(other.phone) == number:
            reasons.append("same phone")
        if reasons:
            matches.append(
                {"id": str(other.id), "company_name": other.company_name, "reasons": reasons}
            )
    return matches[:10]


def rescore(db: Session, prospect: Prospect) -> None:
    setting = db.scalar(
        select(BusinessSetting.setting_value).where(
            BusinessSetting.workspace_id == prospect.workspace_id,
            BusinessSetting.setting_key == "lead_scoring",
        )
    )
    contacts = db.scalars(
        select(ProspectContact).where(ProspectContact.prospect_id == prospect.id)
    )
    has_contact = bool(prospect.email or prospect.phone) or any(c.email or c.phone for c in contacts)
    prospect.qualification_score, prospect.score_breakdown = scoring.score(
        prospect.assessment, has_contact, scoring.weights_from_setting(setting)
    )


def _log(db, prospect, user_id, activity_type, summary) -> None:
    db.add(
        LeadActivity(
            workspace_id=prospect.workspace_id, prospect_id=prospect.id, actor_user_id=user_id,
            activity_type=activity_type, summary=summary,
        )
    )


def _audit(db, prospect, user_id, action, request_id) -> None:
    audit.record(
        db, actor_id=str(user_id), action=action, entity_type="prospect",
        entity_id=str(prospect.id), workspace_id=prospect.workspace_id, correlation_id=request_id,
    )


def create(
    db: Session, workspace: BusinessWorkspace, body: ProspectCreate, user_id: UUID, request_id: str
) -> Prospect:
    if not body.allow_duplicate:
        matches = possible_duplicates(
            db, workspace.id, name=body.company_name, city=body.city, website=body.website,
            email=body.email, phone=body.phone,
        )
        if matches:
            raise ApiError(
                409, "possible_duplicate",
                "This may already exist. Review the matches, or send allow_duplicate: true.",
                details={"matches": matches},
            )
    first_stage = stages(db, workspace.id)[0]
    source = LeadSource(
        workspace_id=workspace.id, source_type=body.source.type, source_name=body.source.name,
        source_url=body.source.url,
    )
    db.add(source)
    db.flush()
    values = body.model_dump(exclude={"source", "assessment", "allow_duplicate"})
    prospect = Prospect(
        **{k: (v or None) for k, v in values.items()},
        workspace_id=workspace.id, assessment=body.assessment.model_dump(),
        name_key=name_key(body.company_name), website_key=website_key(body.website),
        source_id=source.id, pipeline_stage_id=first_stage.id,
    )
    db.add(prospect)
    db.flush()
    rescore(db, prospect)
    _log(db, prospect, user_id, "created", "Prospect added")
    _audit(db, prospect, user_id, "prospect.created", request_id)
    db.commit()
    return prospect


def update(
    db: Session, prospect: Prospect, body: ProspectUpdate, user_id: UUID, request_id: str
) -> None:
    changes = body.model_dump(exclude_unset=True, exclude={"assessment"})
    for field, value in changes.items():
        setattr(prospect, field, value or None)
    if body.assessment is not None:
        # Only the criteria that were sent are changed.
        prospect.assessment = {
            **prospect.assessment, **body.assessment.model_dump(exclude_unset=True)
        }
    prospect.name_key = name_key(prospect.company_name)
    prospect.website_key = website_key(prospect.website)
    rescore(db, prospect)
    changed = sorted(body.model_fields_set)
    _log(db, prospect, user_id, "updated", "Updated: " + ", ".join(changed))
    _audit(db, prospect, user_id, "prospect.updated", request_id)
    db.commit()


def move_stage(
    db: Session, prospect: Prospect, stage_id: UUID, user_id: UUID, request_id: str
) -> None:
    stage = db.scalar(
        select(PipelineStage).where(
            PipelineStage.id == stage_id, PipelineStage.workspace_id == prospect.workspace_id
        )
    )
    if stage is None:
        raise ApiError(404, "not_found", "Pipeline stage not found.")
    prospect.pipeline_stage_id = stage.id
    _log(db, prospect, user_id, "stage_changed", f"Moved to {stage.name}")
    _audit(db, prospect, user_id, "prospect.stage_changed", request_id)
    db.commit()


def add_contact(
    db: Session, prospect: Prospect, body: ContactCreate, user_id: UUID, request_id: str
) -> ProspectContact:
    values = {k: (v or None) for k, v in body.model_dump().items()}
    contact = ProspectContact(prospect_id=prospect.id, **values)
    db.add(contact)
    db.flush()
    rescore(db, prospect)
    _log(db, prospect, user_id, "contact_added", "Contact added")
    _audit(db, prospect, user_id, "contact.created", request_id)
    db.commit()
    return contact


def add_activity(
    db: Session, prospect: Prospect, body: ActivityCreate, user_id: UUID, request_id: str
) -> None:
    _log(db, prospect, user_id, body.activity_type, body.summary)
    _audit(db, prospect, user_id, "activity.created", request_id)
    db.commit()


def search(
    db: Session, workspace_id: UUID, *, query: str | None = None, city: str | None = None,
    stage_id: UUID | None = None, min_score: int | None = None, status: str = "active",
    limit: int = 25, after: UUID | None = None,
) -> list[Prospect]:
    statement = select(Prospect).where(
        Prospect.workspace_id == workspace_id, Prospect.status == status
    )
    if query:
        statement = statement.where(Prospect.company_name.icontains(query, autoescape=True))
    if city:
        statement = statement.where(Prospect.city.icontains(city, autoescape=True))
    if stage_id:
        statement = statement.where(Prospect.pipeline_stage_id == stage_id)
    if min_score is not None:
        statement = statement.where(Prospect.qualification_score >= min_score)
    if after:
        last = find(db, workspace_id, after)
        statement = statement.where(
            or_(
                Prospect.created_at < last.created_at,
                and_(Prospect.created_at == last.created_at, Prospect.id < last.id),
            )
        )
    statement = statement.order_by(Prospect.created_at.desc(), Prospect.id.desc()).limit(limit)
    return list(db.scalars(statement))

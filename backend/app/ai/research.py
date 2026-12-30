"""Prospect discovery. Finds candidates for a person to review; it never saves a prospect.

No language model is involved, so no business detail can be invented.
"""

import json
import logging
import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AgentRun, AgentStep, BusinessWorkspace, LeadSource, ToolExecution, User
from app.schemas.ai import ResearchInput
from app.search.tavily import SearchError, SearchProvider, SearchResult
from app.services import audit, crm
from app.services.duplicates import SHARED_HOSTS

logger = logging.getLogger("neo_jarvis")

# One basic search costs the same however many results it returns, so ask for spares
# and put likely businesses ahead of list pages.
SEARCH_POOL = 10

DIRECTORY_HOSTS = {"afriqcenter.com", "findglocal.com", "zimbabweyp.com"}
DIRECTORY_PATH = re.compile(r"/(annuaire|category|categories|directory|listings?|genre)/", re.I)
DIRECTORY_TITLE = re.compile(
    r"\btop\s+\d+\b|\b\d+\s+(addresses|listings|companies|contractors)\b|\bdirectory\b"
    r"|\b(companies|contractors|firms|businesses|suppliers)\s+in\b|\bpage\s+\d+\b",
    re.I,
)
# Title parts that describe a page instead of naming a business.
NOT_A_NAME = re.compile(
    r"^(home|home ?page|welcome|contact( us)?|about( us)?)$|^(top|best|leading)\b"
    r"|\b(company|services)\s+in\b",
    re.I,
)
PLATFORM_SUFFIX = re.compile(r"\s+on\s+(Instagram|Facebook|TikTok|LinkedIn|X)\b.*", re.I | re.S)
PLATFORM_NAMES = {"instagram", "facebook", "tiktok", "linkedin", "x", "youtube"}


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.").removeprefix("m.")


def _is_directory(result: SearchResult) -> bool:
    return (
        _host(result.url) in DIRECTORY_HOSTS
        or bool(DIRECTORY_PATH.search(urlsplit(result.url).path))
        or bool(DIRECTORY_TITLE.search(result.title))
    )


def _name_from_host(host: str) -> str:
    labels = [part for part in host.split(".") if part not in {"com", "co", "org", "net", "zw", "za"}]
    return " ".join(labels).replace("-", " ").title() or host


def _business_name(result: SearchResult) -> str:
    """A best guess from the page title. A person must still confirm it."""
    host = _host(result.url)
    title = PLATFORM_SUFFIX.sub("", result.title.strip())
    if not title.lower().startswith(("http://", "https://", "www.")):
        for part in re.split(r"\s+[|\-–—•]\s+", title):
            part = part.strip()
            if part and part.lower() not in PLATFORM_NAMES and not NOT_A_NAME.search(part):
                return part[:200]
    return (host if host in SHARED_HOSTS else _name_from_host(host))[:200]


def _candidate(
    db: Session, workspace: BusinessWorkspace, number: int, result: SearchResult,
    wanted: ResearchInput, saved_urls: set[str],
) -> dict:
    host = _host(result.url)
    found = {
        "number": number,
        "title": result.title[:300],
        "url": result.url[:500],
        "snippet": result.snippet,
        "already_saved_from_this_page": result.url[:500] in saved_urls,
    }
    if _is_directory(result):
        # A list of businesses is useful to read, but is not itself a prospect.
        return {**found, "page_type": "directory", "possible_duplicates": [],
                "suggested_prospect": None}
    name = _business_name(result)
    return {
        **found,
        "page_type": "likely_business",
        "possible_duplicates": crm.possible_duplicates(
            db, workspace.id, name=name, city=wanted.city, website=result.url,
            email=None, phone=None,
        ),
        # Ready to edit and send to POST /prospects. Website stays empty on purpose:
        # nobody has confirmed that the page is the business's own site.
        "suggested_prospect": {
            "company_name": name,
            "city": wanted.city,
            "country": wanted.country,
            "industry": wanted.industry,
            "website": None,
            "source": {
                "type": "social" if host in SHARED_HOSTS else "website",
                "name": host[:200],
                "url": result.url[:500],
            },
            "assessment": {"website_status": "unknown"},
        },
    }


def run_research(
    db: Session,
    search: SearchProvider,
    workspace: BusinessWorkspace,
    user: User,
    wanted: ResearchInput,
    request_id: str,
) -> AgentRun:
    run = AgentRun(
        workspace_id=workspace.id, requested_by=user.id, agent_type="research",
        model_provider=search.name, model_name="search-basic",
    )
    db.add(run)
    db.commit()  # do not hold a transaction open while waiting for the search

    query = f"{wanted.industry} companies in {wanted.city}, {wanted.country} contact"
    execution = ToolExecution(
        workspace_id=workspace.id, agent_run_id=run.id, tool_name="web_search",
        input_summary=query[:500], status="failed",
    )
    try:
        saved_urls = set(
            db.scalars(select(LeadSource.source_url).where(LeadSource.workspace_id == workspace.id))
        )
        found = [
            result
            for result in search.search(query, SEARCH_POOL)
            if result.url.lower().startswith(("http://", "https://"))
        ]
        found.sort(key=_is_directory)  # stable: search ranking is kept within each group
        candidates = [
            _candidate(db, workspace, number, result, wanted, saved_urls)
            for number, result in enumerate(found[: wanted.max_results], start=1)
        ]
        run.status = "succeeded"
        run.result_text = json.dumps(candidates)
        execution.status = "succeeded"
        execution.result_ref = {"results": len(candidates)}
    except SearchError as error:
        run.status, run.error_code, run.result_text = "failed", error.code, error.message
    except Exception:
        logger.exception("Research run failed, request_id=%s", request_id)
        run.status, run.error_code = "failed", "internal_error"

    run.finished_at = execution.finished_at = datetime.now(UTC)
    db.add(execution)
    db.add(
        AgentStep(
            agent_run_id=run.id, step_number=1, step_type="tool", summary="Web search",
            status=execution.status,
        )
    )
    audit.record(
        db, actor_id=str(user.id), action="ai.research", entity_type="agent_run",
        entity_id=str(run.id), workspace_id=workspace.id, outcome=run.status,
        correlation_id=request_id,
    )
    db.commit()
    return run

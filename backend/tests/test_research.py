import json

import httpx
import pytest
from sqlalchemy import select, update
from test_identity import app, db, login, world  # noqa: F401  (shared fixtures)

from app.ai.research import _business_name
from app.models import Prospect, Role, WorkspaceMembership
from app.search.tavily import SearchError, SearchResult, TavilySearch


class Fake:
    name = "fake"

    def __init__(self, *results, error=None):
        self.results, self.error, self.queries = list(results), error, []

    def search(self, query, max_results):
        self.queries.append(query)
        if self.error:
            raise self.error
        return self.results


RESULT = SearchResult("Example Builders | Quality work", "https://example.co.zw/contact", "We build.")


def research(client, app, workspace_id, fake, **extra):
    app.state.search_provider = fake
    return client.post(
        f"/api/v1/workspaces/{workspace_id}/ai/runs",
        json={
            "task_type": "research_prospects",
            "input": {"industry": "construction", "city": "Bulawayo", **extra},
        },
    )


def test_candidates_are_returned_but_not_saved(app, db, world):
    client = login(app)
    fake = Fake(RESULT, SearchResult("Bad", "javascript:alert(1)", ""))
    data = research(client, app, world["neotech"], fake).json()["data"]
    assert data["status"] == "succeeded" and len(data["candidates"]) == 1
    assert "Bulawayo, Zimbabwe" in fake.queries[0]
    assert db.scalar(select(Prospect)) is None
    path = f"/api/v1/workspaces/{world['neotech']}/ai/runs/{data['id']}"
    assert client.get(path).json()["data"]["candidates"] == data["candidates"]


def test_suggestion_can_be_saved_and_is_then_flagged(app, world):
    client = login(app)
    first = research(client, app, world["neotech"], Fake(RESULT)).json()["data"]["candidates"][0]
    body = first["suggested_prospect"]
    assert body["company_name"] == "Example Builders"
    saved = client.post(f"/api/v1/workspaces/{world['neotech']}/prospects", json=body)
    assert saved.status_code == 201, saved.text
    again = research(client, app, world["neotech"], Fake(RESULT)).json()["data"]["candidates"][0]
    assert again["already_saved_from_this_page"] and again["possible_duplicates"]
    # Another business's records do not leak into the warnings.
    other = research(client, app, world["neocoaching"], Fake(RESULT)).json()["data"]["candidates"][0]
    assert not other["already_saved_from_this_page"] and not other["possible_duplicates"]


def test_directories_are_flagged_and_listed_last(app, world):
    directories = [
        ("Construction companies in Bulawayo: 43 addresses | AfriQcenter",
         "https://afriqcenter.com/annuaire/zimbabwe/bulawayo/construction-companies"),
        ("Construction Companies in Bulawayo - Page 8", "https://www.findglocal.com/ZW/x/8"),
        ("Top 41 Construction Companies in Bulawayo", "https://unknown-list.example/bulawayo"),
    ]
    fake = Fake(*(SearchResult(title, url, "") for title, url in directories), RESULT)
    found = research(login(app), app, world["neotech"], fake, max_results=2).json()["data"]
    first, second = found["candidates"]
    assert (first["page_type"], first["number"]) == ("likely_business", 1)
    assert second["page_type"] == "directory" and second["suggested_prospect"] is None


@pytest.mark.parametrize("title,url,name", [
    ("https://maco.builders/", "https://maco.builders", "Maco Builders"),
    ('Yusafe Construction on Instagram: "Building since 2002 - real sites"',
     "https://www.instagram.com/p/abc", "Yusafe Construction"),
    ("Home | Acme Civils", "https://acme.co.zw", "Acme Civils"),
    ("Top Construction Company In Bulawayo - Maco Builders", "https://maco.builders", "Maco Builders"),
    ("Contact Us", "https://delta-roofing.co.zw/contact", "Delta Roofing"),
])
def test_suggested_names(title, url, name):
    assert _business_name(SearchResult(title, url, "")) == name


def test_failures_permissions_and_limits(app, db, world):
    client = login(app)
    assert research(client, app, world["neotech"], None).status_code == 503
    assert research(client, app, world["other"], Fake()).status_code == 404
    assert research(client, app, world["neotech"], Fake(), max_results=50).status_code == 422
    error = SearchError("search_limit_reached", "Out of credits.")
    data = research(client, app, world["neotech"], Fake(error=error)).json()["data"]
    assert (data["status"], data["error_code"]) == ("failed", "search_limit_reached")
    viewer = db.scalar(select(Role.id).where(Role.name == "read_only"))
    db.execute(update(WorkspaceMembership).values(role_id=viewer))
    db.commit()
    assert research(client, app, world["neotech"], Fake()).status_code == 403


def test_tavily_adapter():
    def handler(request):
        assert str(request.url) == "https://api.tavily.com/search"
        assert request.headers["authorization"] == "Bearer tvly-test"
        assert json.loads(request.content)["search_depth"] == "basic"
        item = {"title": "T", "url": "https://a.co", "content": "c" * 999}
        return httpx.Response(200, json={"results": [item]})

    results = TavilySearch("tvly-test", transport=httpx.MockTransport(handler)).search("q", 3)
    assert results[0].url == "https://a.co" and len(results[0].snippet) == 300


@pytest.mark.parametrize("status,code", [(401, "search_auth_failed"), (432, "search_limit_reached"), (500, "search_error")])
def test_tavily_errors(status, code):
    search = TavilySearch("k", transport=httpx.MockTransport(lambda _: httpx.Response(status)))
    with pytest.raises(SearchError) as raised:
        search.search("q", 1)
    assert raised.value.code == code

import json

from sqlalchemy import select, update
from test_ai import Scripted, ask, calls, says
from test_identity import app, db, login, world  # noqa: F401  (shared fixtures)

from app.models import Role, WorkspaceMembership
from app.services import scoring
from app.services.duplicates import name_key, phone_key, website_key


def new(name="Example Construction (Pvt) Ltd", **extra):
    return {
        "company_name": name,
        "city": "Bulawayo",
        "source": {"type": "directory", "name": "Local directory"},
        **extra,
    }


def base(world, business="neotech"):
    return f"/api/v1/workspaces/{world[business]}"


FULL = {
    "website_status": "none", "clear_business_activity": True, "potential_digital_needs": True,
    "business_relevance": True, "commercial_opportunity": True,
}


def test_normalisation():
    assert name_key("Example Construction (Pvt) Ltd") == name_key("example construction")
    assert website_key("https://www.Example.co.zw/a") == "example.co.zw"
    assert website_key("https://facebook.com/one") != website_key("https://facebook.com/two")
    assert phone_key("+263 77 123 4567") == phone_key("077 123 4567")


def test_custom_weights_must_be_valid():
    assert scoring.weights_from_setting({"weights": {"weak_website": 500}}) == scoring.DEFAULT_WEIGHTS


def test_create_score_and_read(app, world):
    client = login(app)
    made = client.post(f"{base(world)}/prospects", json=new(assessment=FULL))
    assert made.status_code == 201, made.text
    data = made.json()["data"]
    assert data["qualification_score"] == 85  # no contact details yet
    assert data["pipeline_stage"]["name"] == "Discovered"
    path = f"{base(world)}/prospects/{data['id']}"
    contact = client.post(f"{path}/contacts", json={"full_name": "A Person", "phone": "0771234567"})
    assert contact.status_code == 201, contact.text
    read = client.get(path).json()["data"]
    assert read["qualification_score"] == 100
    assert read["source"]["name"] == "Local directory" and len(read["contacts"]) == 1


def test_partial_assessment_update_keeps_other_answers(app, world):
    client = login(app)
    made = client.post(f"{base(world)}/prospects", json=new(assessment=FULL)).json()["data"]
    path = f"{base(world)}/prospects/{made['id']}"
    changed = client.patch(path, json={"assessment": {"website_status": "adequate"}}).json()["data"]
    assert changed["qualification_score"] == 60
    assert client.patch(path, json={"company_name": None}).status_code == 422


def test_source_is_required(app, world):
    body = new()
    del body["source"]
    assert login(app).post(f"{base(world)}/prospects", json=body).status_code == 422


def test_duplicates_are_flagged(app, world):
    client = login(app)
    url = f"{base(world)}/prospects"
    client.post(url, json=new())
    again = client.post(url, json=new("example construction"))
    assert again.status_code == 409
    assert again.json()["error"]["details"]["matches"][0]["reasons"] == ["same name"]
    forced = client.post(url, json=new("example construction", allow_duplicate=True))
    assert forced.status_code == 201
    read = client.get(f"{url}/{forced.json()['data']['id']}").json()["data"]
    assert len(read["possible_duplicates"]) == 1
    # Another business has its own list.
    assert client.post(f"{base(world, 'neocoaching')}/prospects", json=new()).status_code == 201


def test_search_pagination_stage_and_activity(app, world):
    client = login(app)
    url = f"{base(world)}/prospects"
    first = client.post(url, json=new("Alpha", assessment=FULL)).json()["data"]
    client.post(url, json=new("Beta"))
    page = client.get(f"{url}?limit=1").json()
    rest = client.get(f"{url}?limit=1&cursor={page['pagination']['next_cursor']}").json()
    assert [page["data"][0]["company_name"], rest["data"][0]["company_name"]] == ["Beta", "Alpha"]
    assert [p["company_name"] for p in client.get(f"{url}?min_score=50").json()["data"]] == ["Alpha"]
    assert client.get(f"{url}?q=%25").json()["data"] == []

    stages = client.get(f"{base(world)}/pipeline-stages").json()["data"]
    moved = client.patch(f"{url}/{first['id']}/stage", json={"stage_id": stages[2]["id"]})
    assert moved.json()["data"]["pipeline_stage"]["name"] == "Qualified"
    note = {"activity_type": "call", "summary": "Spoke to reception"}
    assert client.post(f"{url}/{first['id']}/activities", json=note).status_code == 201

    foreign = client.get(f"{base(world, 'neocoaching')}/pipeline-stages").json()["data"][0]["id"]
    assert client.patch(f"{url}/{first['id']}/stage", json={"stage_id": foreign}).status_code == 404


def test_isolation_and_read_only(app, db, world):
    client = login(app)
    made = client.post(f"{base(world)}/prospects", json=new()).json()["data"]
    wrong = f"{base(world, 'neocoaching')}/prospects/{made['id']}"
    assert client.get(wrong).status_code == 404
    assert client.patch(wrong, json={"city": "Harare"}).status_code == 404
    assert login(app, "other@example.com").get(f"{base(world)}/prospects").status_code == 404

    viewer = db.scalar(select(Role.id).where(Role.name == "read_only"))
    db.execute(update(WorkspaceMembership).values(role_id=viewer))
    db.commit()
    assert client.get(f"{base(world)}/prospects").status_code == 200
    assert client.post(f"{base(world)}/prospects", json=new("Gamma")).status_code == 403


def test_jarvis_search_tool_is_scoped_and_hides_contact_details(app, world):
    client = login(app)
    client.post(f"{base(world)}/prospects", json=new(phone="0771234567", email="a@b.co"))
    client.post(f"{base(world, 'neocoaching')}/prospects", json=new("Not NeoTech's"))
    model = Scripted(calls("search_prospects", '{"city": "bulawayo"}'), says("One."))
    data = ask(app, world["neotech"], model, client=client).json()["data"]
    result = data["tool_results"][0]["result"]
    assert [p["company_name"] for p in result["prospects"]] == ["Example Construction (Pvt) Ltd"]
    assert "0771234567" not in json.dumps(result) and "a@b.co" not in json.dumps(result)

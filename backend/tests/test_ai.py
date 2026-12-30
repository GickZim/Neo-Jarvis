"""AI layer tests. No network or API key is needed: the model is scripted."""

import json

import httpx
import pytest
from sqlalchemy import select, update
from test_identity import app, db, login, world  # noqa: F401  (shared fixtures)

from app.ai.provider import ModelReply, OpenAICompatibleProvider, ProviderError, ToolCall
from app.models import AgentRun, Role, ToolExecution, WorkspaceMembership


class Scripted:
    name, model = "scripted", "scripted-1"

    def __init__(self, *turns):
        self.turns, self.seen = list(turns), []

    def generate(self, messages, tools):
        self.seen.append(list(messages))
        turn = self.turns.pop(0) if len(self.turns) > 1 else self.turns[0]
        if isinstance(turn, Exception):
            raise turn
        return turn


def says(text):
    return ModelReply(text, [], {"role": "assistant", "content": text}, {"total_tokens": 5})


def calls(name, arguments="{}"):
    return ModelReply("", [ToolCall("c1", name, arguments)], {"role": "assistant"}, {"total_tokens": 7})


def ask(app, workspace_id, provider, message="Tell me about this business", client=None):
    app.state.ai_provider = provider
    return (client or login(app)).post(
        f"/api/v1/workspaces/{workspace_id}/ai/runs",
        json={"task_type": "assistant_chat", "input": {"message": message}},
    )


def test_approved_tool_returns_its_real_result(app, db, world):
    model = Scripted(calls("get_business_profile"), says("This is NeoTech."))
    data = ask(app, world["neotech"], model).json()["data"]
    assert data["status"] == "succeeded" and data["answer"] == "This is NeoTech."
    assert data["tool_results"][0]["result"]["name"] == "NeoTech"
    assert data["token_usage"]["total_tokens"] == 12
    # The model was given the same real result.
    assert json.loads(model.seen[1][-1]["content"])["slug"] == "neotech"
    assert db.scalar(select(ToolExecution.status)) == "succeeded"


def test_run_and_steps_can_be_read_back_but_not_from_another_business(app, world):
    client = login(app)
    run = ask(app, world["neotech"], Scripted(says("Hi")), client=client).json()["data"]
    base = f"/api/v1/workspaces/{world['neotech']}/ai/runs/{run['id']}"
    assert client.get(base).json()["data"]["answer"] == "Hi"
    assert client.get(base + "/steps").json()["data"][-1]["type"] == "answer"
    wrong = f"/api/v1/workspaces/{world['neocoaching']}/ai/runs/{run['id']}"
    assert client.get(wrong).status_code == 404
    assert login(app, "other@example.com").get(base).status_code == 404


@pytest.mark.parametrize(
    "name,arguments,error",
    [
        ("delete_everything", "{}", "unknown_tool"),
        ("get_business_profile", '{"workspace_id": "other"}', "invalid_arguments"),
        ("get_recent_activity", '{"limit": 500}', "invalid_arguments"),
        ("get_recent_activity", "not json", "invalid_arguments"),
    ],
)
def test_bad_tool_requests_are_refused(app, world, name, arguments, error):
    data = ask(app, world["neotech"], Scripted(calls(name, arguments), says("ok"))).json()["data"]
    assert data["tool_results"][0]["result"] == {"error": error}


def test_activity_only_covers_the_current_business(app, world):
    model = Scripted(calls("get_recent_activity"), says("done"))
    data = ask(app, world["neotech"], model).json()["data"]
    actions = [e["action"] for e in data["tool_results"][0]["result"]["events"]]
    assert actions.count("workspace.created") == 1


def test_a_looping_model_is_stopped(app, world):
    data = ask(app, world["neotech"], Scripted(calls("get_business_profile"))).json()["data"]
    assert (data["status"], data["error_code"]) == ("failed", "step_limit_reached")


def test_provider_failure_is_reported(app, world):
    error = ProviderError("provider_rate_limited", "Limit reached.")
    data = ask(app, world["neotech"], Scripted(error)).json()["data"]
    assert (data["status"], data["error_code"]) == ("failed", "provider_rate_limited")


def test_permission_and_configuration(app, db, world):
    assert ask(app, world["neotech"], None).status_code == 503
    assert ask(app, world["other"], Scripted(says("x"))).status_code == 404
    viewer = db.scalar(select(Role.id).where(Role.name == "read_only"))
    db.execute(update(WorkspaceMembership).values(role_id=viewer))
    db.commit()
    assert ask(app, world["neotech"], Scripted(says("x"))).status_code == 403
    assert db.scalar(select(AgentRun)) is None


def test_runs_are_rate_limited(app, world):
    client = login(app)
    codes = [ask(app, world["neotech"], Scripted(says("x")), client=client).status_code for _ in range(11)]
    assert codes == [200] * 10 + [429]


def test_adapter_keeps_the_assistant_message_intact():
    message = {
        "role": "assistant",
        "tool_calls": [
            {
                "id": "1",
                "type": "function",
                "function": {"name": "get_business_profile", "arguments": "{}"},
                "extra_content": {"google": {"thought_signature": "abc"}},
            }
        ],
    }

    def handler(request):
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer key"
        return httpx.Response(200, json={"choices": [{"message": message}]})

    provider = OpenAICompatibleProvider(
        name="t", base_url="https://x.test/v1", api_key="key", model="m",
        transport=httpx.MockTransport(handler),
    )
    reply = provider.generate([], [])
    assert reply.message == message and reply.tool_calls[0].name == "get_business_profile"


@pytest.mark.parametrize("status,code", [(401, "provider_auth_failed"), (429, "provider_rate_limited"), (500, "provider_error")])
def test_adapter_maps_errors(status, code):
    provider = OpenAICompatibleProvider(
        name="t", base_url="https://x.test", api_key="key", model="m",
        transport=httpx.MockTransport(lambda _: httpx.Response(status)),
    )
    with pytest.raises(ProviderError) as raised:
        provider.generate([], [])
    assert raised.value.code == code

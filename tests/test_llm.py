from dataclasses import replace
import httpx
from fastapi.testclient import TestClient
from app.main import create_app
from app.llm import ModelClient, LLMUnavailable
from app.schemas import Draft
from test_api import start

def mock_model(monkeypatch,outputs):
    seq=iter(outputs)
    def call(url,**kwargs):
        value=next(seq)
        if isinstance(value,Exception):raise value
        return httpx.Response(200,request=httpx.Request("POST",url),json={"choices":[{"message":{"content":value}}],"usage":{"total_tokens":32}})
    monkeypatch.setattr("app.llm.httpx.post",call)

def test_llm_general_revision(settings,monkeypatch):
    settings=replace(settings,provider="ollama",base_url="http://localhost:11434/v1",guest_llm=True)
    mock_model(monkeypatch,[
      '{"kind":"general","steps":["Write a short introduction","Check the result"]}',
      '{"title":"Intro","sections":{"Draft":"Hello"}}',
      '{"passed":false,"issues":["Include the name"],"summary":"Incomplete"}',
      '{"title":"Intro","sections":{"Draft":"Hello, I am Ashvini."}}',
      '{"passed":true,"issues":[],"summary":"Matches the goal"}'
    ])
    with TestClient(create_app(settings)) as c:
        c.get("/api/session");r=start(c,"Write a short introduction for Ashvini",mode="llm")
        assert r["status"]=="completed" and r["mode"]=="llm"
        assert r["revision"]==1 and r["llm_calls"]==5 and r["tokens"]==160

def test_llm_planning_failure_falls_back(settings,monkeypatch):
    settings=replace(settings,provider="ollama",guest_llm=True)
    mock_model(monkeypatch,[httpx.ConnectError("fake")])
    with TestClient(create_app(settings)) as c:
        c.get("/api/session");r=start(c,"Calculate 5+6",mode="llm")
        assert r["requested_mode"]=="llm" and r["mode"]=="demo"
        assert r["status"]=="completed" and "fallback" not in r["final_answer"] and "offline" in r["note"]

def test_invalid_worker_output_not_completed(settings,monkeypatch):
    settings=replace(settings,provider="ollama",guest_llm=True)
    mock_model(monkeypatch,['{"kind":"general","steps":["Draft"]}','{"title":"Empty","sections":{"a":""}}','{"title":"","sections":{}}'])
    with TestClient(create_app(settings)) as c:
        c.get("/api/session");r=start(c,"Write an introduction",mode="llm")
        assert r["status"]=="failed" and not r["final_answer"] and r["llm_calls"]==3

def test_review_schema_error_not_completed(settings,monkeypatch):
    settings=replace(settings,provider="ollama",guest_llm=True)
    mock_model(monkeypatch,['{"kind":"general","steps":["Draft"]}','{"title":"Intro","sections":{"Text":"Hi"}}','not JSON','{"passed":true}'])
    with TestClient(create_app(settings)) as c:
        c.get("/api/session");r=start(c,"Write an introduction",mode="llm")
        assert r["status"]=="needs_revision" and not r["final_answer"] and r["draft"]

def test_revision_limit(settings,monkeypatch):
    settings=replace(settings,provider="ollama",guest_llm=True)
    draft='{"title":"Draft","sections":{"Text":"Hi"}}'
    fail='{"passed":false,"issues":["Missing requested detail"],"summary":"Incomplete"}'
    mock_model(monkeypatch,['{"kind":"general","steps":["Draft"]}',draft,fail,draft,fail,draft,fail])
    with TestClient(create_app(settings)) as c:
        c.get("/api/session");r=start(c,"Write an introduction",mode="llm")
        assert r["status"]=="needs_revision" and r["revision"]==2 and not r["final_answer"]

def test_model_budget(settings):
    import pytest
    c=ModelClient(replace(settings,provider="ollama",max_calls=1),calls=1)
    with pytest.raises(LLMUnavailable):c.ask(Draft,"test",{})

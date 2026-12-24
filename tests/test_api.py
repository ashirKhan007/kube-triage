import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app import kube, main

SAMPLE = json.loads(Path("samples/oom.json").read_text())


@pytest.fixture
def client(monkeypatch):
    for name in ("AI_BASE_URL", "AI_MODEL", "AI_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    with TestClient(main.app) as test_client:
        yield test_client


def use_model(client, monkeypatch, handler):
    monkeypatch.setenv("AI_BASE_URL", "http://model/v1")
    monkeypatch.setenv("AI_MODEL", "test-model")
    client.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_health_and_metrics(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert "kube_triage_findings_total" in client.get("/metrics/").text


def test_works_without_ai(client):
    body = client.post("/diagnose", json=SAMPLE).json()
    assert body["ai_status"] == "disabled"
    assert body["findings"][0]["rule"] == "oom-killed"


def test_ai_summary_never_receives_the_password(client, monkeypatch):
    sent = []

    def handler(request):
        sent.append(request.content.decode())
        return httpx.Response(200, json={"choices": [{"message": {"content": " Raise the limit. "}}]})

    use_model(client, monkeypatch, handler)
    body = client.post("/diagnose", json=SAMPLE).json()
    assert body["ai_status"] == "ok" and body["ai_summary"] == "Raise the limit."
    assert "heap usage" in sent[0] and "hunter2" not in sent[0]


@pytest.mark.parametrize("response", [
    httpx.Response(500), httpx.Response(200, text="not json"), httpx.Response(200, json={"choices": []})])
def test_model_failure_keeps_rule_findings(client, monkeypatch, response):
    use_model(client, monkeypatch, lambda request: response)
    body = client.post("/diagnose", json=SAMPLE).json()
    assert body["ai_status"] == "failed" and body["findings"]


def test_alerts_need_a_cluster(client):
    assert client.post("/alerts", json={"alerts": []}).status_code == 503


def test_alerts_diagnose_each_firing_pod_once(client, monkeypatch):
    def api(request):
        path = request.url.path
        if path.endswith("/gone"):
            return httpx.Response(404)
        if path.endswith("/log"):
            return httpx.Response(200, text="connect: connection refused")
        if path.endswith("/events"):
            return httpx.Response(200, json={"items": [{"reason": "FailedMount", "message": "x"}]})
        return httpx.Response(200, json={"status": SAMPLE["status"]})

    monkeypatch.setattr(kube, "in_cluster", lambda: True)
    monkeypatch.setattr(kube, "cluster_client", lambda: httpx.AsyncClient(
        base_url="http://api", transport=httpx.MockTransport(api)))
    alert = lambda pod, status="firing": {"status": status, "labels": {"namespace": "payments", "pod": pod}}
    payload = {"alerts": [alert("a"), alert("a"), alert("gone"), alert("b", "resolved"),
                          {"status": "firing", "labels": {}}]}
    body = client.post("/alerts", json=payload).json()
    assert [d["pod"] for d in body] == ["a"]
    assert {"oom-killed", "volume-mount", "connection-refused"} <= {f["rule"] for f in body[0]["findings"]}

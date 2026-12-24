import logging
from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Request
from prometheus_client import Counter, Histogram, make_asgi_app

from . import ai, kube, rules
from .models import Diagnosis, Incident

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("kube-triage")

FINDINGS = Counter("kube_triage_findings_total", "Problems found, by rule", ["rule"])
AI_CALLS = Counter("kube_triage_ai_calls_total", "AI summary requests, by result", ["result"])
DURATION = Histogram("kube_triage_diagnosis_seconds", "Time to diagnose one pod",
                     buckets=(0.01, 0.1, 0.5, 1, 5, 15, 30, 60))


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient() as client:
        app.state.http = client
        yield


app = FastAPI(title="kube-triage", description="Explains why a Kubernetes pod is failing", lifespan=lifespan)
app.mount("/metrics", make_asgi_app())


async def run(incident: Incident, client: httpx.AsyncClient) -> Diagnosis:
    with DURATION.time():
        findings = rules.diagnose(incident)
        for finding in findings:
            FINDINGS.labels(finding.rule).inc()
        result = Diagnosis(namespace=incident.namespace, pod=incident.pod, findings=findings)
        if ai.is_enabled():
            result.ai_summary = await ai.summarise(incident, findings, client)
            result.ai_status = "ok" if result.ai_summary else "failed"
            AI_CALLS.labels(result.ai_status).inc()
        return result


@app.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/diagnose")
async def diagnose(incident: Incident, request: Request) -> Diagnosis:
    """Diagnose from data in the request. Needs no cluster."""
    return await run(incident, request.app.state.http)


async def diagnose_live(namespace: str, pod: str, client: httpx.AsyncClient) -> Diagnosis:
    async with kube.cluster_client() as cluster:
        incident = await kube.collect(cluster, namespace, pod)
    return await run(incident, client)


@app.post("/alerts")
async def alerts(payload: dict[str, Any], request: Request) -> list[Diagnosis]:
    """Webhook for Prometheus Alertmanager. Diagnoses each pod that is named in a firing alert."""
    if not kube.in_cluster():
        raise HTTPException(503, "This endpoint works only inside a Kubernetes cluster")
    pods = {(a["labels"]["namespace"], a["labels"]["pod"]) for a in payload.get("alerts", [])
            if a.get("status") == "firing" and {"namespace", "pod"} <= a.get("labels", {}).keys()}
    results = []
    for namespace, pod in sorted(pods)[:10]:
        try:
            result = await diagnose_live(namespace, pod, request.app.state.http)
        except httpx.HTTPError as error:
            log.warning("Could not read %s/%s: %s", namespace, pod, type(error).__name__)
            continue
        log.info("diagnosis %s", result.model_dump_json())
        results.append(result)
    return results

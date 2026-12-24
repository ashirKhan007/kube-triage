"""Reads pod details from the Kubernetes API with the pod's own read-only service account."""

import os
import ssl
from pathlib import Path
from urllib.parse import quote

import httpx

from .models import Incident

ACCOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")


def in_cluster() -> bool:
    return "KUBERNETES_SERVICE_HOST" in os.environ and (ACCOUNT / "token").exists()


def cluster_client() -> httpx.AsyncClient:
    host, port = os.environ["KUBERNETES_SERVICE_HOST"], os.environ.get("KUBERNETES_SERVICE_PORT", "443")
    host = f"[{host}]" if ":" in host else host
    return httpx.AsyncClient(
        base_url=f"https://{host}:{port}",
        verify=ssl.create_default_context(cafile=str(ACCOUNT / "ca.crt")),
        # Read on every call because Kubernetes rotates this token.
        headers={"Authorization": f"Bearer {(ACCOUNT / 'token').read_text().strip()}"},
        timeout=10)


async def collect(client: httpx.AsyncClient, namespace: str, pod: str) -> Incident:
    base = f"/api/v1/namespaces/{quote(namespace, safe='')}"
    response = await client.get(f"{base}/pods/{quote(pod, safe='')}")
    response.raise_for_status()
    status = response.json().get("status", {})

    events = await client.get(f"{base}/events", params={"fieldSelector": f"involvedObject.name={pod}"})
    items = events.json().get("items", []) if events.is_success else []

    logs = []
    for container in status.get("containerStatuses") or []:
        # After a crash, the useful lines are in the previous run.
        for previous in ("true", "false"):
            result = await client.get(f"{base}/pods/{quote(pod, safe='')}/log", params={
                "container": container["name"], "previous": previous, "tailLines": 100})
            if result.is_success and result.text:
                logs.append(result.text)
                break

    return Incident(namespace=namespace, pod=pod, status=status, logs="\n".join(logs)[-200_000:],
                    events=[f"{e.get('reason', '')}: {e.get('message', '')}" for e in items][-200:])

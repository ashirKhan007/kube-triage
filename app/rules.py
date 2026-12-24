"""Deterministic checks. These run first, so the service is useful without an AI model."""

import re

from .models import Finding, Incident


def _containers(incident: Incident) -> list[dict]:
    status = incident.status
    return (status.get("initContainerStatuses") or []) + (status.get("containerStatuses") or [])


def _state_reasons(container: dict) -> list[tuple[str, dict]]:
    """(reason, details) for the current and the previous state of a container."""
    found = []
    for key in ("state", "lastState"):
        for details in (container.get(key) or {}).values():
            if details and details.get("reason"):
                found.append((details["reason"], details))
    return found


def _first_line(text: str, pattern: str) -> str | None:
    for line in text.splitlines():
        if re.search(pattern, line, re.IGNORECASE):
            return line.strip()[:300]
    return None


def check_containers(incident: Incident) -> list[Finding]:
    findings = []
    for container in _containers(incident):
        name = container.get("name", "unknown")
        reasons = dict(reversed(_state_reasons(container)))
        if "OOMKilled" in reasons:
            findings.append(Finding(
                rule="oom-killed", severity="critical",
                summary=f"Container '{name}' ran out of memory and was killed.",
                evidence=f"reason=OOMKilled exitCode={reasons['OOMKilled'].get('exitCode')}",
                suggestions=[
                    "Compare memory usage with the container's memory limit.",
                    "Raise the limit if usage is expected, or look for a memory leak if it keeps growing.",
                ]))
        if "ImagePullBackOff" in reasons or "ErrImagePull" in reasons:
            findings.append(Finding(
                rule="image-pull", severity="critical",
                summary=f"The image for container '{name}' cannot be pulled.",
                evidence=f"image={container.get('image', 'unknown')}",
                suggestions=[
                    "Check that the image name and tag exist in the registry.",
                    "Check imagePullSecrets if the registry is private.",
                ]))
        if "CreateContainerConfigError" in reasons:
            findings.append(Finding(
                rule="missing-config", severity="critical",
                summary=f"Container '{name}' refers to configuration that is missing.",
                evidence=reasons["CreateContainerConfigError"].get("message", "CreateContainerConfigError"),
                suggestions=["Create the missing ConfigMap or Secret, or fix its name or key in the pod spec."]))
        if "CrashLoopBackOff" in reasons:
            findings.append(Finding(
                rule="crash-loop", severity="critical",
                summary=f"Container '{name}' keeps crashing after it starts.",
                evidence=f"restartCount={container.get('restartCount', 0)}",
                suggestions=["Read the logs of the previous run: kubectl logs <pod> -c <container> --previous"]))
    return findings


EVENT_RULES = [
    ("scheduling", "critical", r"FailedScheduling|nodes are available",
     "The pod cannot be placed on any node.",
     ["Compare the pod's CPU and memory requests with free capacity on the nodes.",
      "Check node selectors, affinity rules and taints."]),
    ("probe-failure", "warning", r"(liveness|readiness|startup) probe failed",
     "A health probe is failing.",
     ["Check the probe's path, port and timeout.",
      "Add a startupProbe if the application is slow to start."]),
    ("volume-mount", "critical", r"FailedMount|FailedAttachVolume",
     "A volume cannot be mounted.",
     ["Check that the PVC is bound and that the referenced Secret or ConfigMap exists."]),
]

LOG_RULES = [
    ("connection-refused", "warning", r"connection refused|ECONNREFUSED",
     "The application cannot reach a service it depends on.",
     ["Check that the target Service has endpoints: kubectl get endpoints",
      "Check the host and port in the application's configuration."]),
    ("dns-failure", "warning", r"no such host|ENOTFOUND|name or service not known",
     "A hostname cannot be resolved.",
     ["Check the service name and namespace, for example db.prod.svc.cluster.local.",
      "Check that CoreDNS is healthy."]),
    ("auth-failure", "warning", r"access denied for user|authentication failed|401 unauthorized",
     "A login to another system was rejected.",
     ["Check whether the credential was rotated and whether the pod restarted afterwards."]),
]


def diagnose(incident: Incident) -> list[Finding]:
    findings = check_containers(incident)
    for source, rules in (("\n".join(incident.events), EVENT_RULES), (incident.logs, LOG_RULES)):
        for rule, severity, pattern, summary, suggestions in rules:
            if line := _first_line(source, pattern):
                findings.append(Finding(rule=rule, severity=severity, summary=summary,
                                        evidence=line, suggestions=suggestions))
    order = {"critical": 0, "warning": 1, "info": 2}
    return sorted(findings, key=lambda f: order[f.severity])

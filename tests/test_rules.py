import json
from pathlib import Path

import pytest

from app.models import Incident
from app.rules import diagnose


def names(**kwargs):
    return [f.rule for f in diagnose(Incident(pod="p", **kwargs))]


def container(state=None, last=None, **extra):
    return {"containerStatuses": [{"name": "web", "state": state or {}, "lastState": last or {}, **extra}]}


def test_sample_finds_memory_problem_and_crash_loop():
    sample = json.loads(Path("samples/oom.json").read_text())
    rules = [f.rule for f in diagnose(Incident(**sample))]
    assert rules == ["oom-killed", "crash-loop", "probe-failure"]


@pytest.mark.parametrize("reason,rule", [
    ("ImagePullBackOff", "image-pull"), ("ErrImagePull", "image-pull"),
    ("CreateContainerConfigError", "missing-config"), ("CrashLoopBackOff", "crash-loop")])
def test_waiting_reasons(reason, rule):
    assert names(status=container({"waiting": {"reason": reason}})) == [rule]


def test_init_containers_are_checked():
    status = {"initContainerStatuses": [{"name": "init", "state": {"waiting": {"reason": "ErrImagePull"}}}]}
    assert names(status=status) == ["image-pull"]


@pytest.mark.parametrize("event,rule", [
    ("FailedScheduling: 0/3 nodes are available: insufficient memory", "scheduling"),
    ("Unhealthy: Liveness probe failed: timeout", "probe-failure"),
    ("FailedMount: secret not found", "volume-mount")])
def test_events(event, rule):
    assert names(events=[event]) == [rule]


@pytest.mark.parametrize("line,rule", [
    ("dial tcp 10.0.0.5:6379: connect: connection refused", "connection-refused"),
    ("getaddrinfo ENOTFOUND redis", "dns-failure"),
    ("Access denied for user 'app'@'10.1.1.1'", "auth-failure")])
def test_logs(line, rule):
    assert names(logs=line) == [rule]


def test_healthy_pod_has_no_findings():
    assert names(status=container({"running": {"startedAt": "now"}}), logs="INFO ready") == []


def test_null_fields_from_the_api_are_accepted():
    assert names(status={"containerStatuses": None, "initContainerStatuses": None}) == []

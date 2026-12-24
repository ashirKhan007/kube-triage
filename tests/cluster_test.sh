#!/usr/bin/env bash
# Needs a cluster with kube-triage installed. Uses a port-forward to reach the service.
set -euo pipefail

kubectl apply -f samples/bad-image.yaml
kubectl -n kube-triage port-forward deployment/kube-triage 8080:8080 >/dev/null &
trap 'kill $!; kubectl delete -f samples/bad-image.yaml --wait=false' EXIT

payload='{"alerts":[{"status":"firing","labels":{"namespace":"default","pod":"bad-image"}}]}'
for _ in $(seq 30); do
  sleep 3
  answer=$(curl -sf localhost:8080/alerts -H 'Content-Type: application/json' -d "$payload" || true)
  if grep -q '"rule":"image-pull"' <<<"$answer"; then
    echo "$answer"
    exit 0
  fi
done
echo "The broken image was not diagnosed. Last answer: $answer" >&2
exit 1

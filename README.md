# kube-triage

An AI assistant for DevOps teams. When a Kubernetes pod fails, it reads the pod's status, events and logs, then explains the likely cause and what to check next.

```mermaid
flowchart LR
  P[Prometheus] --> A[Alertmanager] -->|webhook| T[kube-triage]
  K[Kubernetes API] -->|status, events, logs| T
  T --> R[Rules] --> D[Redaction] --> M[AI model]
  M --> O[Diagnosis]
  R --> O
```

## How it works

1. Alertmanager sends an alert that names a failing pod.
2. The service reads that pod with a read-only account.
3. Rules look for known problems: out of memory, bad image, missing config, failed probes, scheduling, refused connections and more.
4. Passwords, tokens, emails and Pakistani mobile numbers are masked.
5. An AI model writes a short explanation. If the model is off or down, the rule findings are still returned.

The service never changes the cluster, and it cannot read Kubernetes Secrets. Masking is based on patterns, so for sensitive logs use a model that runs inside your own network.

## Try it without a cluster

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --port 8080
```

In a second terminal:

```bash
curl -s localhost:8080/diagnose -H 'Content-Type: application/json' -d @samples/oom.json
```

API docs are at http://localhost:8080/docs.

## Turn on AI

Any API that follows the OpenAI chat format works. This example is free and runs on your computer with [Ollama](https://ollama.com):

```bash
ollama pull llama3.2
export AI_BASE_URL=http://localhost:11434/v1 AI_MODEL=llama3.2
uvicorn app.main:app --port 8080
```

For a hosted model, also set `AI_API_KEY`.

## Run it in a local cluster

Needs Docker, kubectl and [kind](https://kind.sigs.k8s.io).

```bash
kind create cluster
docker build -t kube-triage:local .
kind load docker-image kube-triage:local
kubectl apply -k deploy/overlays/local
kubectl -n kube-triage rollout status deployment/kube-triage
bash tests/cluster_test.sh
```

The last command creates a pod with a broken image and prints the diagnosis.

## Deploy to Azure

This creates paid resources. Run `terraform destroy` when you finish.

1. `cd terraform && terraform init && terraform apply -var key_vault_name=<unique-name>`
2. Give your own user the role "Key Vault Secrets Officer" on the vault, then add a secret named `ai-api-key`.
3. Copy the Terraform outputs into `deploy/overlays/aks/secret-provider.yaml`.
4. Create the `kube-triage` namespace and a ConfigMap named `kube-triage-ai` in it, with `AI_BASE_URL` and `AI_MODEL`.
5. Install Argo CD, then run `kubectl apply -f deploy/argocd/application.yaml`.

After that, every push to `main` is tested, built and deployed: GitHub Actions updates the image tag in this repo and Argo CD applies it.

For alerts, install kube-prometheus-stack with `deploy/monitoring/alertmanager-values.yaml`, then apply `deploy/monitoring/monitoring.yaml`.

## Project layout

| Path | Contents |
|---|---|
| `app/` | FastAPI service: rules, redaction, AI call, Kubernetes client |
| `tests/` | Unit tests, API tests and a test in a real cluster |
| `deploy/` | Kustomize manifests, Argo CD application, Prometheus alerts |
| `terraform/` | AKS cluster, Key Vault and workload identity |

Built with AI-assisted development.

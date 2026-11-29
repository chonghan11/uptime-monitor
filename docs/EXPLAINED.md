# How it all fits together

```
 you push code -> GitHub Actions: test, scan, build, sign -> image in GHCR
                                                                 |
                       runs on: Compose (laptop) / AWS (Terraform) / Kubernetes (Argo CD)
                                                                 |
        checker -> Postgres <- web -> /metrics -> Prometheus -> Grafana and alerts
```

## 1. The app (`app/`)

- `checker.py` visits each site, saves the result, and opens an incident after 3 failures in a row. One success closes it.
- `web.py` serves the status page, JSON, health checks and metrics.
- `analyse.py` checks any website typed into the search bar. Because strangers choose the address, it blocks private and internal addresses, rechecks every redirect, connects to the address it checked and limits requests (SSRF protection).
- `db.py` holds all SQL. A unique index guarantees one open incident per site.
- Two processes, so the web side can be scaled without checking every site twice.

**Q: Why keep sites in a file instead of an "add site" API?** A saved, open list would let anyone make the server call addresses forever. The search bar does one guarded check and saves nothing.

## 2. Docker (`Dockerfile`, `docker-compose.yml`)

- An **image** is the packaged app; a **container** is a running copy of it.
- Requirements are copied and installed before the code, so code changes reuse the cached install.
- Runs as user 10001, not root.
- `CMD ["..."]` form makes the app process 1, so it receives the stop signal.
- `.dockerignore` allows only the needed files, so `.env` cannot end up in the image.
- Compose services reach each other by service name (`db`, `web`).
- `depends_on: service_healthy` waits until Postgres accepts connections, not just until it starts.
- The database has a **volume**, so data survives the container being replaced.

## 3. Monitoring (`deploy/`)

- Prometheus **pulls** `/metrics` every 15 s and stores the history.
- Grafana draws it. The dashboard is a file, so it is rebuilt automatically.
- Alerts: site down, checker stalled, status page down, slow response.

**Q: Why alert on a stalled checker?** If it dies, no incident ever opens and everything looks fine.

## 4. Pipeline (`.github/workflows/ci.yml`)

| Step | Catches |
|---|---|
| pytest with a real Postgres | broken behaviour |
| gitleaks | committed passwords and keys |
| pip-audit | libraries with known holes |
| CodeQL | risky code |
| Grype | holes in the finished image |
| Terraform and manifest checks | broken infrastructure files |
| SBOM and cosign | records contents; proves our pipeline built the image |

- Actions are pinned to commit hashes because tags can be moved.
- Signing is "keyless": GitHub proves the workflow's identity, so there is no signing key to leak.

## 5. AWS (`terraform/`)

```
internet -> load balancer (public) -> EC2 running two containers (public) -> RDS Postgres (private)
```

- Terraform describes resources in files; `plan` shows changes, `apply` makes them, `destroy` removes them.
- **State** is Terraform's record of what it created. It contains the database password.
- **Security groups** form a chain: each layer accepts traffic only from the one before.
- Private subnet means no route to or from the internet.
- No SSH; access is through SSM Session Manager.
- Trade-offs to admit: one server, HTTP only, no NAT gateway (so the server sits in a public subnet), 1-day backups.

## 6. Kubernetes (`k8s/`)

| Object | Job |
|---|---|
| Deployment | keeps N identical pods running, replaces failed ones |
| StatefulSet | same, with a stable name and disk, for Postgres |
| Service | a stable name in front of changing pods |
| ConfigMap / Secret | settings / passwords |
| Readiness probe | failing: no traffic |
| Liveness probe | failing: restart |
| HPA | adds web pods when CPU is high |
| PodDisruptionBudget | keeps one web pod during maintenance |
| NetworkPolicy | only the app may reach the database |

- **GitOps (Argo CD):** Git is the source of truth and the cluster is made to match it.
- **Kyverno policy:** refuses this image unless the pipeline signed it. It checks Pods only: checking Deployments too made Kyverno rewrite their image name, so Argo CD never matched Git.
- Argo CD retries a failed or repeated sync with growing delays, so a repair can take a few minutes.
- Known limit: changing the web Service's port number by hand left Argo CD unable to sync (the old and new ports were merged into an invalid Service). Deleting the Service let it be recreated.
- Known limit: the manifests deploy the `latest` tag, so Argo CD does not notice a new image. Next improvement: have the pipeline write the commit tag into `kustomization.yaml`.

## 7. Incidents (`docs/incidents/`)

Detect, fix, write down what happened, then fix the gap. The reports are blameless: they describe the system, not who made a mistake.

## What has and has not been run

| Part | Status |
|---|---|
| App tests, Compose stack, Prometheus, Grafana dashboard loading, one outage drill | Run on a laptop |
| GitHub Actions: tests, secret, dependency, code and image scans, signing | Passed on GitHub |
| Kubernetes manifests, Argo CD sync and self-heal, signature policy (accept and refuse) | Run in a temporary k3s cluster |
| Terraform | Validated only, never applied |
| Email alerts | Never run |

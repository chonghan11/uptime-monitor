# uptime-monitor

Checks a list of websites, records the results in Postgres, opens an incident after repeated failures and shows a status page. It is the workload for a DevOps and reliability project.

## How it works

Two processes share one database:

| Process | Command | Job |
|---|---|---|
| checker | `python -m app.checker` | Checks every site in `monitors.json`, stores results, opens and closes incidents, sends alerts |
| web | `uvicorn app.web:app` | Status page `/`, JSON `/api/status`, health `/healthz` and `/readyz`, Prometheus `/metrics` |

- An incident opens after `FAIL_THRESHOLD` (3) failures in a row and closes on the first success, so one blip does not alert.
- A site shows `STALE` if the checker has not reported for three intervals.
- Check results are kept for 30 days.
- Settings are environment variables; see `.env.example`. The app does not read `.env` by itself.

## Run it on Windows (PowerShell, Docker Desktop running)

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
docker run -d --name uptime-pg -e POSTGRES_PASSWORD=localdev -p 127.0.0.1:5432:5432 postgres:17-alpine
```

In one terminal:

```powershell
$env:DATABASE_URL = "postgresql://postgres:localdev@127.0.0.1:5432/postgres"
.venv\Scripts\python -m app.checker
```

In a second terminal:

```powershell
$env:DATABASE_URL = "postgresql://postgres:localdev@127.0.0.1:5432/postgres"
.venv\Scripts\python -m uvicorn app.web:app --port 8000
```

Open http://localhost:8000.

## Tests

The database tests **delete all rows**, so point `TEST_DATABASE_URL` at a throwaway database. Without it they are skipped.

```powershell
docker exec uptime-pg createdb -U postgres uptime_test
$env:TEST_DATABASE_URL = "postgresql://postgres:localdev@127.0.0.1:5432/uptime_test"
.venv\Scripts\python -m pytest
```

## Full stack with Docker Compose

Create `.env` containing `POSTGRES_PASSWORD=...` and `GRAFANA_PASSWORD=...` (letters and digits), then:

```powershell
docker compose up -d --build
```

Status page http://localhost:8000, Prometheus http://localhost:9090, Grafana http://localhost:3000 (user `admin`). Stop with `docker compose down`.

## Kubernetes

With a local cluster that has the image `uptime-monitor:local` loaded:

```powershell
kubectl create namespace uptime
kubectl -n uptime create secret generic uptime-db --from-literal=password=CHANGEME --from-literal=url=postgresql://uptime:CHANGEME@db:5432/uptime
kubectl apply -k k8s/overlays/local
kubectl -n uptime port-forward service/web 8080:80
```

## AWS (costs money while running)

Needs Terraform, AWS credentials and a public container image.

```powershell
cd terraform
terraform init
terraform apply -var image=ghcr.io/chonghan11/uptime-monitor:latest
terraform destroy -var image=ghcr.io/chonghan11/uptime-monitor:latest
```

The load balancer, server, database and public IP addresses are billed while they exist, so destroy after each session.

## Documentation

- [How it all fits together](docs/EXPLAINED.md)
- [Incident reports](docs/incidents/)

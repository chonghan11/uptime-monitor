# Your task: Dockerfile and Compose

The files are now written. Use this as a self-test: can you explain or rebuild each point?

## 1. `Dockerfile`

One image runs both processes; only the command differs.

- [ ] Base image `python:3.13-slim` (the version the tests ran on)
- [ ] Copy `requirements.txt` and install it **before** copying the code. Why does the order matter?
- [ ] Copy `app/` and `monitors.json`
- [ ] Run as a non-root user
- [ ] Default command starts the web process, listening on `0.0.0.0` port 8000. Why not `127.0.0.1`?
- [ ] Write `CMD` in the `["...", "..."]` form. What happens to `docker stop` otherwise?

Also add a `.dockerignore`. Which folders and files must never end up in the image?

## 2. `docker-compose.yml`

Three services:

- [ ] `db`: `postgres:17-alpine`, a named volume at `/var/lib/postgresql/data`, a healthcheck using `pg_isready`
- [ ] `web`: built from your Dockerfile, port 8000 published, a healthcheck on `/readyz`
- [ ] `checker`: same image, command `python -m app.checker`

Rules:

- [ ] `web` and `checker` wait until `db` is **healthy**, not just started
- [ ] The password comes from a `.env` file that Git ignores, not from the Compose file
- [ ] Inside Compose, what hostname replaces `localhost` in `DATABASE_URL`?
- [ ] Services restart after a crash

Hint: the slim image has no `curl`. Python can make the healthcheck request.

## 3. Check your work

1. `docker compose up -d --build`, then `docker compose ps` shows the services healthy.
2. http://localhost:8000 shows your sites as UP within a minute.
3. Add a fourth service running `nginx:alpine`, add `{"name": "demo", "url": "http://<service name>"}` to `monitors.json`, and rebuild.
4. `docker compose stop <service name>`: after three checks, `docker compose logs checker` shows `ALERT DOWN`.
5. Start it again: the log shows `ALERT RECOVERED`.
6. `docker compose down` then `up -d`: the incident history is still there.
7. `docker compose stop checker` returns quickly rather than taking 10 seconds.

## Be ready to explain

- Image versus container
- Why the database needs a volume and the app does not
- How `web` finds `db` by name
- `/healthz` versus `/readyz`

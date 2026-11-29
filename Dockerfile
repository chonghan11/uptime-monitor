FROM python:3.13-slim

# Logs appear immediately in `docker logs`; no .pyc files in the image.
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv

# Dependencies first: this layer is cached until requirements.txt changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ app/
COPY monitors.json .

# Numeric user so Kubernetes can verify it is not root.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin monitor
USER 10001

EXPOSE 8000
# Exec form: the process is PID 1 and receives SIGTERM from `docker stop`.
CMD ["uvicorn", "app.web:app", "--host", "0.0.0.0", "--port", "8000"]

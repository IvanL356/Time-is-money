FROM python:3.13-slim-bookworm@sha256:b4409e44a3e971621ee4bc2f3dc7a53859980685d261ab7a3a7bd4f0b84445c7
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt requirements-backend.lock ./
RUN pip install --no-cache-dir -r requirements-backend.lock && pip check && useradd --uid 10001 --create-home app && mkdir /data && chown app:app /data
COPY . .
USER app
CMD ["sh", "-c", "python -m src.db_setup --demo && python -m uvicorn backend_app:app --host 0.0.0.0 --port 8000 --workers 1"]

# Official multi-platform Python 3.13 slim-bookworm manifest, verified 2026-10-21.
FROM python:3.13-slim-bookworm@sha256:b4409e44a3e971621ee4bc2f3dc7a53859980685d261ab7a3a7bd4f0b84445c7

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app/src \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    HF_HUB_DISABLE_TELEMETRY=1 \
    DO_NOT_TRACK=1 \
    CREDIT_DIALOGUE_BACKEND=local \
    CREDIT_INTENT_BACKEND=transformer \
    CREDIT_INTENT_DEVICE=cpu \
    CREDIT_INTENT_THREADS=2 \
    OMP_NUM_THREADS=2 \
    OPENBLAS_NUM_THREADS=2 \
    MKL_NUM_THREADS=2 \
    TOKENIZERS_PARALLELISM=false \
    CREDIT_EXCHANGE_DB=/data/exchange.sqlite3 \
    HOME=/tmp
WORKDIR /app

COPY requirements-runtime.lock ./
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && python -m pip install --no-cache-dir -r requirements-runtime.lock \
    && python -m pip check \
    && python -c "import torch; assert torch.version.cuda is None, 'CPU-only runtime required'" \
    && groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home app \
    && mkdir /data && chown app:app /data

COPY src/ ./src/
COPY --chown=10001:10001 models/intent_classifier.joblib models/intent_classifier.joblib
COPY --chown=10001:10001 models/rubert-tiny2-v2/ ./models/rubert-tiny2-v2/
COPY deployment/ ./deployment/
COPY THIRD_PARTY_NOTICES ./
COPY LICENSES/ ./LICENSES/
USER 10001:10001
RUN python deployment/verify_artifacts.py
EXPOSE 8089
HEALTHCHECK --interval=15s --timeout=3s --start-period=20s --retries=3 \
    CMD python deployment/healthcheck.py
CMD ["python", "-m", "uvicorn", "credit_intent.app:app", "--host", "0.0.0.0", "--port", "8089", "--workers", "1"]

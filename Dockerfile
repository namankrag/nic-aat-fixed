# NIC AAT (SSA vs HHO) — FastAPI + plain HTML/CSS/JS, no Node build step.
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Pinned deps (numpy/scipy/pandas/matplotlib/reportlab/fastapi/uvicorn/pytest).
# All ship cp311 manylinux wheels, so no build tools are needed on slim.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Render injects $PORT at runtime; the app itself reads NIC_PORT only in its
# local main() entry point, so uvicorn is launched directly here.
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --log-level warning --no-access-log"]

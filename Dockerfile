# NIC AAT (SSA vs HHO) — FastAPI + plain HTML/CSS/JS, no Node build step.
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# WeasyPrint (Hindi/Kannada PDF) system libs + curl for build-time fonts.
# Pango/HarfBuzz do the Indic complex-text shaping ReportLab cannot.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 curl fontconfig \
 && rm -rf /var/lib/apt/lists/*

# Noto Sans Devanagari + Kannada (Regular/Bold, 753 KB total) for the
# Hindi/Kannada PDF and its Matplotlib chart labels. Downloaded at build
# time (binary fonts never enter git), pinned to a noto-fonts commit.
ARG NOTO_SHA=ffebf8c1ee449e544955a7e813c54f9b73848eac
RUN mkdir -p /usr/share/fonts/truetype/noto \
 && for f in NotoSansDevanagari/NotoSansDevanagari-Regular \
             NotoSansDevanagari/NotoSansDevanagari-Bold \
             NotoSansKannada/NotoSansKannada-Regular \
             NotoSansKannada/NotoSansKannada-Bold; do \
      curl -fsSL -o "/usr/share/fonts/truetype/noto/$(basename "$f").ttf" \
        "https://github.com/notofonts/noto-fonts/raw/${NOTO_SHA}/hinted/ttf/${f}.ttf"; \
    done \
 && fc-cache -f

# Pinned deps (numpy/scipy/pandas/matplotlib/reportlab/fastapi/uvicorn/pytest).
# All ship cp311 manylinux wheels, so no build tools are needed on slim.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Render injects $PORT at runtime; the app itself reads NIC_PORT only in its
# local main() entry point, so uvicorn is launched directly here.
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000} --log-level warning --no-access-log"]

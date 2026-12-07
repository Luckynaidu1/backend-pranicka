# Cloudflare Containers image (build context = repo root). FastAPI lives under api/.
FROM python:3.12-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libpq5 nodejs npm \
  && rm -rf /var/lib/apt/lists/*

COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY api/ .
COPY whatsapp-bridge ./whatsapp-bridge
RUN cd whatsapp-bridge && npm ci --omit=dev \
  && node --check baileys-service.mjs \
  && node --check server.mjs

ENV PYTHONPATH=/app
EXPOSE 8080

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
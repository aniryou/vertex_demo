# One image, three Cloud Run services — APP_MODULE selects which FastAPI app to run.
# Cloud Run requires linux/amd64 (it does NOT run arm64); Cloud Build produces amd64.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

# Overridden per service (sap_stub.app:app | order_actions_stub.app:app | snowflake_stub.app:app)
ENV APP_MODULE=sap_stub.app:app

# Cloud Run injects $PORT. Shell form so $APP_MODULE / $PORT expand.
CMD ["sh", "-c", "exec uvicorn $APP_MODULE --host 0.0.0.0 --port ${PORT:-8080}"]

FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]==3.3.10"
COPY backend/*.py ./
COPY worker/report_jobs.py lab/check_jobs.py lab/check_integration.py lab/simulated_engine.py ./
COPY backend/tests/fixtures/text_matching/cases.json ./cases.json
COPY lab/server.py lab/check_summaries.py lab/demo.html frontend/src/reportsApi.js ./
COPY lab/sprint2/ ./sprint2/
RUN useradd -r lab
USER lab
CMD ["python", "-B", "server.py"]

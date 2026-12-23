FROM python:3.12-slim
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt "psycopg[binary]==3.3.10"
COPY backend/*.py ./
COPY lab/server.py lab/check_summaries.py lab/demo.html frontend/src/reportsApi.js ./
RUN useradd -r lab
USER lab
CMD ["python", "-B", "server.py"]

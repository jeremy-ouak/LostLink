FROM python:3.12-slim
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py registration.py login.py logout.py auth_state.py session_access.py ./
COPY reports.py report_gateway.py report_fields.py report_photo.py ./
COPY matching_reasons.py match_reasons_api.py ./
COPY tests/test_matching_reasons.py tests/test_match_reasons_api.py ./tests/
COPY tests/test_registration.py tests/test_registration_flow.py tests/test_login.py ./tests/
COPY tests/check_login.py tests/check_session.py tests/test_session.py ./tests/
COPY tests/check_logout.py tests/test_logout.py ./tests/
COPY tests/check_isolation.py tests/test_account_isolation.py ./tests/
COPY tests/test_reports.py tests/test_found_summaries.py tests/test_my_reports.py ./tests/
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

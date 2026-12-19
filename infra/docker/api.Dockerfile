FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/srv
WORKDIR /srv
COPY apps/api/requirements.txt apps/api/requirements-dev.txt /tmp/
RUN pip install --no-cache-dir -r /tmp/requirements-dev.txt
RUN useradd --create-home app
# Uploaded documents. A named volume mounted here takes this ownership.
RUN mkdir -p /data/uploads && chown app /data/uploads
COPY apps/api /srv
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

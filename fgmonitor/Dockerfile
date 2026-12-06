FROM python:3.12-slim

WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

COPY monitor.py task_a_batch.py monitor_service.py notifications.py dashboard.html ./
USER 65532:65532

CMD ["python", "monitor_service.py"]

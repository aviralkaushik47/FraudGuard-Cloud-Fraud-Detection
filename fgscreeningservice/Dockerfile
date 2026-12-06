FROM python:3.12-slim
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py screening.py ./
EXPOSE 8070
CMD ["python", "app.py"]

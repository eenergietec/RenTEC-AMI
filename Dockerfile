FROM python:3.11

WORKDIR /app

# Pre-install critical dependencies to help resolver
RUN pip install --no-cache-dir six Pillow

# Dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Source code
COPY . .

# Environment
ENV FLASK_APP=app.py
ENV PYTHONUNBUFFERED=1

EXPOSE 5000

CMD ["gunicorn", "--bind", "0.0.0.0:5000", "app:app"]

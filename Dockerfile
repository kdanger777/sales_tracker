FROM python:3.11-slim

EXPOSE 5000

# Keeps Python from generating .pyc files in the container
ENV PYTHONDONTWRITEBYTECODE=1

# Turns off buffering for easier container logging
ENV PYTHONUNBUFFERED=1

# Every pinned package ships a prebuilt wheel for Python 3.11, so no compiler is needed
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

WORKDIR /app
COPY . /app

# The database lives here. Mount permanent storage on it, or leads vanish on restart.
RUN mkdir -p /app/data
ENV DATABASE_URL=sqlite:////app/data/sales_tracker.db

# The app runs as this non-root user. The entrypoint starts as root only to give it
# /app/data, because hosts usually mount storage there owned by root.
RUN adduser -u 5678 --disabled-password --gecos "" appuser && chown -R appuser /app
ENTRYPOINT ["/app/docker-entrypoint.sh"]

# Needs APP_PASSWORD and SECRET_KEY. Keep one worker: wrong password guesses are counted in memory.
CMD ["sh", "-c", "exec gunicorn --workers 1 --threads 4 --bind 0.0.0.0:${PORT:-5000} 'app:create_app()'"]

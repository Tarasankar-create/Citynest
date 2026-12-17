FROM python:3.13-slim

# Prevent python from buffering logs
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

# System dependencies (build-essential + libpq-dev: needed to build psycopg2)
RUN apt-get update && apt-get install -y \
    build-essential \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Work directory
WORKDIR /app

# Install dependencies
COPY requirements.txt .

RUN pip install --no-cache-dir -r requirements.txt

# Copy project
COPY . .

# Create static/media directories
RUN mkdir -p /app/staticfiles /app/media

# Expose port
EXPOSE 8000

# Start Daphne (ASGI: serves HTTP + PropertyChat websockets)
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "CityNest.asgi:application"]

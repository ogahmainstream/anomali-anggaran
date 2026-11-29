FROM python:3.11-slim

# Install libgomp1 for ONNX Runtime CPU multi-threading
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Create non-root user (UID 1000)
RUN useradd -m -u 1000 user
ENV HOME=/home/user
WORKDIR /app

# Install lightweight cloud dependencies without PyTorch/Ultralytics/OpenCV
COPY requirements-cloud.txt .
RUN pip install --no-cache-dir -r requirements-cloud.txt

COPY . .

# Ensure upload and data directories exist with write permissions
RUN mkdir -p /app/data /app/static/uploads/originals /app/static/uploads/annotated \
    && chown -R user:user /app /home/user \
    && chmod -R 775 /app/data /app/static/uploads

USER user

EXPOSE 7860

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860}"]

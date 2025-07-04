# Use an official Python runtime as a parent image
FROM python:3.10-slim-bullseye AS builder

# Set a reliable Debian mirror
RUN echo 'Acquire::Retries "3";' > /etc/apt/apt.conf.d/80-retries && \
    echo 'Acquire::http::Timeout "120";' >> /etc/apt/apt.conf.d/80-retries && \
    echo 'Acquire::https::Timeout "120";' >> /etc/apt/apt.conf.d/80-retries

# Update package lists with retry logic
RUN set -e; \
    for i in 1 2 3 4 5; do \
        apt-get update --allow-insecure-repositories && \
        { echo "Package lists updated successfully"; break; } || { \
            echo "Attempt $i/5 failed, retrying in 10 seconds..."; \
            sleep 10; \
            rm -rf /var/lib/apt/lists/*; \
            if [ $i -eq 5 ]; then echo "Giving up"; exit 1; fi; \
        }; \
    done

# Install required tools with retry logic
RUN set -e; \
    for i in 1 2 3 4 5; do \
        apt-get install -y --no-install-recommends \
            ca-certificates \
            gnupg \
            lsb-release \
            curl \
            apt-transport-https \
            && { echo "Tools installed successfully"; break; } || { \
                echo "Attempt $i/5 failed, retrying in 10 seconds..."; \
                sleep 10; \
                apt-get clean; \
                if [ $i -eq 5 ]; then echo "Giving up"; exit 1; fi; \
            }; \
    done && \
    rm -rf /var/lib/apt/lists/*

# Update CA certificates
RUN update-ca-certificates --fresh

# Set environment variables
ENV \
    # Python settings
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # Pip settings
    PIP_NO_CACHE_DIR=off \
    PIP_DISABLE_PIP_VERSION_CHECK=on \
    PIP_DEFAULT_TIMEOUT=100 \
    # HuggingFace cache
    HF_HOME="/tmp/huggingface" \
    # Matplotlib config
    MPLCONFIGDIR="/tmp/matplotlib"

# Install base tools with retry logic
RUN set -e; \
    for i in 1 2 3 4 5; do \
        apt-get update && \
        apt-get install -y --no-install-recommends \
            ca-certificates \
            gnupg \
            lsb-release \
            curl && \
        { echo "Package installation successful"; break; } || { \
            echo "Attempt $i/5 failed, retrying in 10 seconds..."; \
            sleep 10; \
            rm -rf /var/lib/apt/lists/*; \
            if [ $i -eq 5 ]; then echo "Giving up"; exit 1; fi; \
        }; \
    done && \
    rm -rf /var/lib/apt/lists/*

# Add Debian security key
RUN mkdir -p /etc/apt/keyrings && \
    curl -fsSL https://packages.wazuh.com/key/GPG-KEY-WAZUH | gpg --dearmor -o /etc/apt/keyrings/wazuh.gpg && \
    echo "deb [signed-by=/etc/apt/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" | tee /etc/apt/sources.list.d/wazuh.list

# Install system dependencies in groups with retries
RUN set -e; \
    for i in 1 2 3 4 5; do \
        apt-get update && \
        apt-get install -y --no-install-recommends \
            build-essential \
            wget \
            git \
            ffmpeg \
            libavcodec-extra \
            sox \
            libsox-fmt-mp3 \
            portaudio19-dev \
            libsndfile1 \
            libsndfile1-dev \
            python3-dev \
            python3-pip \
            python3-setuptools \
            python3-wheel \
            libgomp1 \
            libsm6 \
            libxext6 \
            libgl1-mesa-glx \
            libcairo2-dev \
            libcairo2 \
            libopenblas-dev \
            libssl-dev \
            liblzma-dev \
            libbz2-dev \
            zlib1g-dev \
            libreadline-dev \
            libsqlite3-dev \
            libffi-dev \
            libxml2-dev \
            libxmlsec1-dev \
            llvm \
            tk-dev && \
        { echo "Dependency installation successful"; break; } || { \
            echo "Attempt $i/5 failed, retrying in 10 seconds..."; \
            sleep 10; \
            rm -rf /var/lib/apt/lists/*; \
            if [ $i -eq 5 ]; then echo "Giving up"; exit 1; fi; \
        }; \
    done && \
    rm -rf /var/lib/apt/lists/*

# Set the working directory
WORKDIR /app

# Copy only the requirements file first to leverage Docker cache
COPY requirements.txt ./

# Install Python dependencies with security updates
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

# Runtime stage with security updates
FROM python:3.10-slim-bullseye

# Set environment variables
ENV \
    # Python settings
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    # Pip settings
    PIP_NO_CACHE_DIR=off \
    PIP_DISABLE_PIP_VERSION_CHECK=on \
    # Application paths
    HF_HOME="/data/huggingface" \
    UPLOAD_FOLDER="/data/uploads" \
    INDEX_DIR="/data/index" \
    # Security
    PYTHONPATH="/app"

# Install runtime dependencies (with retries for network hiccups)
RUN set -e; \
    for i in 1 2 3 4 5; do \
        apt-get update && \
        apt-get install -y --no-install-recommends \
            libgomp1 \
            ffmpeg \
            libsm6 \
            libxext6 \
            libgl1-mesa-glx \
            wget && \
        { echo "Runtime packages installed"; break; } || { \
            echo "Attempt $i/5 failed, retrying in 10 seconds..."; \
            sleep 10; \
            apt-get clean; \
            rm -rf /var/lib/apt/lists/*; \
            if [ $i -eq 5 ]; then echo "Giving up"; exit 1; fi; \
        }; \
    done && \
    rm -rf /var/lib/apt/lists/*

# Create app user and directories first
RUN groupadd -r appuser && useradd -r -g appuser appuser \
    && mkdir -p /app /data /app/static /app/data \
    && chown -R appuser:appuser /app /data \
    && chmod -R 755 /app \
    && chmod -R 777 /data

# Create application directories with correct permissions
RUN mkdir -p /app/data/uploads /app/data/indices /app/data/huggingface /app/cache \
    && chown -R appuser:appuser /app /data \
    && chmod -R 755 /app/data /app/cache

# Set environment variables for model and library caches
ENV XDG_CACHE_HOME=/app/cache
ENV HUGGINGFACE_HUB_CACHE=/app/cache/huggingface
ENV TRANSFORMERS_CACHE=/app/cache/huggingface
ENV TORCH_HOME=/app/cache/torch
ENV MPLCONFIGDIR=/app/cache/matplotlib

# Create cache subdirectories and set permissions
RUN mkdir -p $HUGGINGFACE_HUB_CACHE $TORCH_HOME $MPLCONFIGDIR \
    && chown -R appuser:appuser /app/cache \
    && chmod -R 755 /app/cache

# Set working directory
WORKDIR /app

# Copy requirements files
COPY --chown=appuser:appuser requirements.txt requirements-test.txt ./

# Install test dependencies as root
USER root
RUN pip install --no-cache-dir -r requirements-test.txt

# Switch back to appuser
USER appuser

# Copy installed packages from builder
COPY --from=builder --chown=appuser:appuser /usr/local/lib/python3.10/site-packages /usr/local/lib/python3.10/site-packages
COPY --from=builder --chown=appuser:appuser /usr/local/bin/uvicorn /usr/local/bin/uvicorn

# Switch to non-root user
USER appuser

# Create necessary directories for the application
RUN mkdir -p /app/static /app/tests

# Set ownership and permissions for all directories
RUN chown -R appuser:appuser /app && \
    chmod -R 755 /app/static

# Copy application code (exclude audio files and tests)
COPY --chown=appuser:appuser . .

# Remove any audio files that might have been copied (they'll be mounted as volumes)


# Ensure static directory exists and has correct permissions
RUN mkdir -p /app/static && \
    chown -R appuser:appuser /app/static && \
    chmod -R 755 /app/static

# Expose the port the app runs on
EXPOSE 8000

# Create a volume for persistent data
VOLUME ["/data"]

# Command to run the application
# Run the application with debug logging
# Disable reload in container as it can cause issues with file watching
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "debug", "--no-use-colors"]

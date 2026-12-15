# AI Security Lab container image.
# Dependencies are installed from requirements.lock with hash checking, then the
# app itself without dependencies, so the image contains exactly the locked set.
FROM python:3.13-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    AILAB_DATA_DIR=/data

WORKDIR /app
COPY requirements.lock ./
RUN pip install --require-hashes --no-deps -r requirements.lock

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-deps . && python -m compileall -q /usr/local/lib/python3.13/site-packages/ailab

# Run as an unprivileged user; only /data is writable (see compose.yaml).
RUN useradd --create-home --uid 10001 lab && mkdir -p /data && chown lab:lab /data
USER lab
VOLUME ["/data"]
EXPOSE 8765

# Inside a container the server must listen on all of the container's
# interfaces for a published port to reach it, so the acknowledgement flag is
# passed here. compose.yaml publishes the port on the host's 127.0.0.1 only.
CMD ["ailab", "run", "--host", "0.0.0.0", "--port", "8765", "--i-understand-this-is-vulnerable"]

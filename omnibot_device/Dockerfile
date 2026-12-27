# Self-contained ARM64 image for Raspberry Pi 4B (Debian 13 trixie + RPi libcamera/Picamera2)
FROM debian:trixie-slim

ARG HTTP_PROXY
ARG HTTPS_PROXY
ARG NO_PROXY

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    OMNIBOT_DATA_DIR=/data

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
    && curl -fsSL https://archive.raspberrypi.com/debian/pool/main/r/raspberrypi-archive-keyring/raspberrypi-archive-keyring_2025.1+rpt1_all.deb \
        -o /tmp/rpi-keyring.deb \
    && dpkg -i /tmp/rpi-keyring.deb \
    && rm -f /tmp/rpi-keyring.deb \
    && printf "Types: deb\nURIs: http://archive.raspberrypi.com/debian/\nSuites: trixie\nComponents: main\nSigned-By: /usr/share/keyrings/raspberrypi-archive-keyring.pgp\n" \
        > /etc/apt/sources.list.d/raspi.sources \
    && apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        python3-pip \
        python3-picamera2 \
        libcamera-ipa \
        python3-opencv \
        python3-numpy \
        python3-smbus2 \
        python3-serial \
        raspi-utils-core \
        libcap2 \
        tesseract-ocr \
        tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*

# Install web layer via pip without disturbing apt-managed libcamera/picamera2 bindings
RUN pip3 install --no-cache-dir --break-system-packages \
        "fastapi>=0.110" \
        "uvicorn>=0.29" \
        "pydantic>=2.0" \
        "httpx>=0.27"

WORKDIR /app
COPY omnibot_device/ /app/omnibot_device/
COPY tests/ /app/tests/
COPY pyproject.toml /app/pyproject.toml

EXPOSE 8765

CMD ["python3", "-m", "omnibot_device.app"]

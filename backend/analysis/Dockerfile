# Build explicitly with docker build -t spur-analysis:1 backend/analysis.
FROM python:3.12-slim-bookworm@sha256:632b142d1919e68b62ff253ce73cec78dc0ea7ae7809f096f50e36311ac3d0b2
RUN apt-get update && apt-get install -y --no-install-recommends fonts-wqy-zenhei \
    && apt-get clean && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir --only-binary=:all: \
    numpy==2.2.6 pandas==2.3.3 scipy==1.15.3 networkx==3.5 matplotlib==3.10.3
USER 65534:65534

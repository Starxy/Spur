# Example extension. The base image is built locally from ../Dockerfile.
FROM spur-analysis:1
COPY spread.py /app/spread.py
ENTRYPOINT ["python", "-I", "-B", "/app/spread.py"]

# Base image pinned by digest (python:3.13-slim, the same digest as apps/hpa-demo)
# (Comment added 2026-12-06 to make a new image tag and so test the ArgoCD flow; it changes nothing at runtime.)
FROM python@sha256:7249d5587b78209a006dc4a3b5340678f84ea729239193aa559962cd8c1fce50

LABEL org.opencontainers.image.source="https://github.com/zulhardy-lab/devops-projects"
LABEL org.opencontainers.image.description="The Dreadnought: a small browser game about commanding a starship"

WORKDIR /app
COPY server.py .
COPY static/ static/

# Run as an unprivileged user, not root
USER 10001:10001
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOST=0.0.0.0 PORT=8080
EXPOSE 8080
CMD ["python", "/app/server.py"]

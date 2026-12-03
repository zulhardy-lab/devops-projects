# Base image pinned by digest (python:3.13-slim, the same digest as the other apps)
FROM python@sha256:7249d5587b78209a006dc4a3b5340678f84ea729239193aa559962cd8c1fce50

LABEL org.opencontainers.image.source="https://github.com/zulhardy-lab/devops-projects"
LABEL org.opencontainers.image.description="Zulhardy's profile page: a Flask site with a blog, comments and logins"

WORKDIR /app
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY flask_app.py entrypoint.sh ./
COPY templates/ templates/
COPY static/ static/

# /data holds the database. Created and owned by the unprivileged user so the volume is writable
# (also when the container runs with a read-only root filesystem and no volume mounted).
RUN mkdir /data && chown 10001:10001 /data && chmod +x entrypoint.sh
VOLUME /data

# Run as an unprivileged user, not root
USER 10001:10001
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8080
EXPOSE 8080
CMD ["/app/entrypoint.sh"]

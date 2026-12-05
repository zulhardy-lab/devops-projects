# Base image pinned by digest (python:3.13-slim, the same digest as the other apps)
FROM python@sha256:7249d5587b78209a006dc4a3b5340678f84ea729239193aa559962cd8c1fce50

LABEL org.opencontainers.image.source="https://github.com/zulhardy-lab/devops-projects"
LABEL org.opencontainers.image.description="Linux Troubleshooting Academy: learn Linux troubleshooting from realistic incidents"

WORKDIR /app
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY wsgi.py entrypoint.sh ./
COPY linux_quiz/ linux_quiz/
COPY migrations/ migrations/
COPY content/ content/
RUN chmod +x entrypoint.sh

# Run as an unprivileged user, not root. Nothing is written to the image's filesystem at runtime.
USER 10001:10001
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8080 FLASK_APP=wsgi
EXPOSE 8080
CMD ["/app/entrypoint.sh"]

FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /srv/app

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt

RUN groupadd --system api \
    && useradd --system --gid api --create-home api

COPY --chown=api:api app ./app
RUN mkdir -p /srv/app/logs && chown api:api /srv/app/logs

USER api

EXPOSE 7777

# Linux 容器：不用 Windows Selector；不用 --reload
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7777", "--loop", "asyncio", "--no-proxy-headers"]

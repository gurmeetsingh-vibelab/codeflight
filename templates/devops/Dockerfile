FROM python:3.11-slim

WORKDIR /app
COPY app/ ./app/

RUN useradd --create-home --shell /bin/bash appuser
USER appuser

ENV PORT=8080
EXPOSE 8080

CMD ["python", "-m", "app.server"]

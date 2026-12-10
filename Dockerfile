FROM python:3.11-slim
WORKDIR /srv/copystand
COPY . .
ENV PYTHONPATH=/srv/copystand/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
EXPOSE 8080
CMD ["python", "-m", "copystand", "--db", "/data/surveys.sqlite", "serve", "--host", "0.0.0.0"]

FROM python:3.11-slim
WORKDIR /workshop
ENV PYTHONPATH=/workshop/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY src ./src
COPY tests ./tests
COPY fixtures ./fixtures
EXPOSE 19380
CMD ["python", "-m", "meridian", "--db", "/data/meridian.sqlite", "serve", "--host", "0.0.0.0", "--port", "19380"]

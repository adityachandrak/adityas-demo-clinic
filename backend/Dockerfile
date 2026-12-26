# The same API as a container. The live site runs on Lambda; this proves it is not tied to it.
FROM python:3.13-slim AS build
COPY requirements.txt requirements-container.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check --target /deps -r requirements.txt -r requirements-container.txt

FROM python:3.13-slim
ENV PYTHONPATH=/deps:/app PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY --from=build /deps /deps
COPY app/ local.py /app/
WORKDIR /app
USER 10001
EXPOSE 8000
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml ./
COPY ratsync ./ratsync
RUN pip install --no-cache-dir . && useradd --system --uid 10001 ratsync && mkdir -p /tmp/ratsync && chown ratsync /tmp/ratsync
USER ratsync
ENTRYPOINT ["ratsync"]
CMD ["daemon"]

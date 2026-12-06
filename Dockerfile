FROM python:3.12.8-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src ./src
COPY data ./data
COPY frontend ./frontend
COPY scripts ./scripts
RUN useradd --system --no-create-home app && chown -R app /app
USER app
EXPOSE 8000
# Default = end-to-end run on the bundled sample data (prices, self-checks, throughput), then exit.
#   docker run --rm yubi-bond                      -> demo
#   docker run --rm -p 8000:8000 yubi-bond serve   -> HTTP API + dashboard
#   docker run --rm -v $PWD:/in yubi-bond price /in/bonds.json --workers 4
ENTRYPOINT ["python", "-m", "src.cli"]
CMD ["demo"]

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 HOST=0.0.0.0 PORT=8200
WORKDIR /app

# Dependencies first, so editing the game does not reinstall them.
COPY pyproject.toml constraints.txt ./
RUN mkdir expedition && touch expedition/__init__.py \
 && pip install --no-cache-dir -c constraints.txt . \
 && pip uninstall -y expedition

COPY expedition ./expedition

RUN useradd --system --no-create-home expedition
USER expedition

EXPOSE 8200
HEALTHCHECK --interval=10s --timeout=3s --start-period=15s \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8200/health', timeout=2)"]
CMD ["python", "-m", "expedition"]

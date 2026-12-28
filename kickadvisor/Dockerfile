FROM python:3.13-slim

# Home Assistant sets BUILD_VERSION; a new version number downloads the code again
ARG BUILD_VERSION=dev
ARG SOURCE=https://github.com/icystorm/Kickbase-Trading-Advisor/archive/refs/heads/main.tar.gz

WORKDIR /app
RUN echo "KickAdvisor ${BUILD_VERSION}" \
 && python -c "import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], '/tmp/app.tar.gz')" "${SOURCE}" \
 && tar xzf /tmp/app.tar.gz --strip-components=1 --exclude='*.db' \
 && rm /tmp/app.tar.gz \
 && pip install --no-cache-dir -r requirements.txt flask waitress

ENV KICK_DATA=/data KICK_DB=/data/player_data.db PYTHONUNBUFFERED=1
CMD ["python", "server.py"]

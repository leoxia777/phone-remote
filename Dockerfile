# SPDX-License-Identifier: AGPL-3.0-or-later
FROM python:3.13-alpine
WORKDIR /app
COPY server/server.py server/address.py server/library.py server/models.py server/qr.py server/index.html server/connect.html server/setup.html server/manage.html server/base.css ./
COPY plugin/.claude-plugin/plugin.json /plugin/.claude-plugin/
ENV PHONE_REMOTE_HOME=/data CLAUDE_SESSIONS_DIR=/sessions CLAUDE_PROJECTS_DIR=/projects PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
USER 1000
EXPOSE 18787
HEALTHCHECK --interval=30s --timeout=3s CMD wget -qO /dev/null http://127.0.0.1:18787/ || exit 1
CMD ["python", "server.py"]

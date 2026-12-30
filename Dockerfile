FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && mkdir private && touch private/.init && chown 10001:10001 private
COPY --chown=10001:10001 checkin.py portal.py panel.py alerts.py theme.py ./
USER 10001:10001
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python","checkin.py","web"]

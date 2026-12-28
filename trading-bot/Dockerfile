FROM python:3.13-slim
WORKDIR /app
COPY . .
ENV BOT_DATA_DIR=/data DASHBOARD_HOST=0.0.0.0 PYTHONUNBUFFERED=1
RUN mkdir -p /data
EXPOSE 8080
CMD ["python", "-m", "tradingbot", "run"]

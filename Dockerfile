FROM python:3.11-slim

WORKDIR /app

# 默认环境变量
ENV MQTT_BROKER="127.0.0.1"
ENV MQTT_PORT=1883
ENV MYSQL_HOST="127.0.0.1"
ENV MYSQL_PORT=3306
ENV MYSQL_USER="root"
ENV MYSQL_PASSWORD="123456"
ENV MYSQL_DB="rcs_db"
ENV RCS_API_BASE="http://127.0.0.1:8080"

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN mkdir -p report

CMD ["pytest","-v","--junitxml=report/test-result.xml"]
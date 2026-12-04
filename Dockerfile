# 后端镜像：FastAPI + 双车道 Worker
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# 先装依赖，利用层缓存
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 再拷代码（config/ 与 data/ 由 compose 挂载，保证 api_key 与历史数据不进镜像）
COPY pyproject.toml ./
COPY src ./src

EXPOSE 8100

CMD ["uvicorn", "src.api.main:app", "--host", "0.0.0.0", "--port", "8100"]

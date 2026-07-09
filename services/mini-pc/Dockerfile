FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PYTHONPATH=/app/services/mini-pc
ENV AUTOEMB_PROFILE=mini-pc-linux
ENV AUTOEMB_DATA_DIR=/data/autoemb
ENV AUTOEMB_NODE_CONFIG=/app/config/nodes.json

WORKDIR /app

COPY services/mini-pc/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY services/mini-pc /app/services/mini-pc
COPY contracts /app/contracts
COPY config /app/config

EXPOSE 8000 50051

CMD ["uvicorn", "autoemb_mini_pc.main:create_mini_pc_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

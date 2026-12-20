# 医疗安全问答系统 —— 前端构建 + 后端运行 多阶段镜像（P1-09）

# ---------- 阶段 1：构建 Vue 前端 ----------
FROM node:22-alpine AS frontend-builder

WORKDIR /frontend

COPY frontend/package*.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build


# ---------- 阶段 2：Python 后端 + 静态前端产物 ----------
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache \
    INDEX_ROOT=/app/index \
    CHROMA_DIR=/app/index \
    CORS_ORIGINS=http://localhost:8000,http://127.0.0.1:8000

# 中文字体（生成说明书 PDF）+ Tesseract 图片 OCR（含中文语言包）+ curl（健康检查）
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        fonts-noto-cjk tesseract-ocr tesseract-ocr-chi-sim curl \
    && rm -rf /var/lib/apt/lists/*

# 先装 torch CPU 版（避免拉取数 GB 的 CUDA 依赖），再装其余依赖
COPY requirements.txt .
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.py .

# 托管前端静态产物（FastAPI 直接服务 frontend/dist）
COPY --from=frontend-builder /frontend/dist /app/frontend/dist

RUN useradd --create-home appuser \
    && chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

# 生产启动只做检查，不自动生成/覆盖知识库；首次部署需先运行：
#   python -m app.cli.init_demo_data（演示）或 python -m app.cli.import_knowledge（正式）
#   ADMIN_BOOTSTRAP_ALLOWED=true python -m app.cli.bootstrap_admin（初始化管理员）
CMD ["uvicorn", "app.api.server:app", "--host", "0.0.0.0", "--port", "8000"]

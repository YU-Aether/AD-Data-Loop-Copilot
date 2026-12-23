#!/usr/bin/env bash
# ============================================================
# AD Data-Loop Copilot 本地一键启动脚本（Linux / macOS / Git Bash）
# 用法：./start.sh
# 可选环境变量：BACKEND_PORT、FRONTEND_PORT、AD_LLM_API_KEY 等（见 .env.example）
# ============================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR"

# ---------- 读取 .env（仅导出非空值） ----------
if [ -f ".env" ]; then
  echo "[env] 加载 .env"
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in
      ""|\#*) continue ;;
    esac
    key="${line%%=*}"
    value="${line#*=}"
    if [ -n "$value" ]; then
      export "$key=$value"
    fi
  done < ".env"
fi

BACKEND_PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

# ---------- 依赖检查 ----------
command -v python3 >/dev/null 2>&1 || { echo "[error] 未找到 python3，请先安装 Python 3.10+"; exit 1; }
command -v npm >/dev/null 2>&1 || { echo "[error] 未找到 npm，请先安装 Node.js 18+"; exit 1; }

PYTHON_BIN="python3"
VENV_DIR="$ROOT_DIR/backend/.venv"
if [ ! -d "$VENV_DIR" ]; then
  echo "[setup] 创建 Python 虚拟环境 backend/.venv"
  "$PYTHON_BIN" -m venv "$VENV_DIR"
fi
VENV_PY="$VENV_DIR/bin/python"

echo "[setup] 安装后端依赖..."
"$VENV_PY" -m pip install --quiet --upgrade pip
"$VENV_PY" -m pip install --quiet -r "$ROOT_DIR/backend/requirements.txt"

if [ ! -d "$ROOT_DIR/frontend/node_modules" ]; then
  echo "[setup] 安装前端依赖..."
  (cd "$ROOT_DIR/frontend" && npm install)
fi

# ---------- 启动前后端 ----------
BACKEND_PID=""
FRONTEND_PID=""

cleanup() {
  echo ""
  echo "[stop] 正在停止前后端服务..."
  [ -n "$FRONTEND_PID" ] && kill "$FRONTEND_PID" 2>/dev/null || true
  [ -n "$BACKEND_PID" ] && kill "$BACKEND_PID" 2>/dev/null || true
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo "[start] 启动后端 FastAPI -> http://localhost:${BACKEND_PORT}"
(
  cd "$ROOT_DIR/backend"
  AD_DATA_DIR="${AD_DATA_DIR:-$ROOT_DIR/backend/data}" \
  exec "$VENV_PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$BACKEND_PORT"
) &
BACKEND_PID=$!

echo "[start] 启动前端 Vite -> http://localhost:${FRONTEND_PORT}"
(
  cd "$ROOT_DIR/frontend"
  VITE_API_TARGET="http://localhost:${BACKEND_PORT}" \
  exec npm run dev -- --port "$FRONTEND_PORT"
) &
FRONTEND_PID=$!

# ---------- 健康检查 ----------
echo "[wait] 等待后端就绪..."
READY=0
for _ in $(seq 1 40); do
  if curl -fsS "http://localhost:${BACKEND_PORT}/api/health" >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 1
done

if [ "$READY" -ne 1 ]; then
  echo "[error] 后端在 40 秒内未就绪，请检查上方日志"
  exit 1
fi

echo ""
echo "============================================================"
echo " AD Data-Loop Copilot 已启动"
echo "   前端界面 : http://localhost:${FRONTEND_PORT}"
echo "   后端 API : http://localhost:${BACKEND_PORT}/docs"
echo "   健康检查 : http://localhost:${BACKEND_PORT}/api/health"
echo "   提示     : 未填写 API Key 时自动进入 Demo Mock 模式"
echo "   停止服务 : 按 Ctrl+C"
echo "============================================================"
echo ""

wait "$BACKEND_PID" "$FRONTEND_PID"

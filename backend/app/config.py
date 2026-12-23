"""全局配置：路径、数据库、Agent 运行参数。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent  # backend/
APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.getenv("AD_DATA_DIR") or str(BASE_DIR / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)

DATABASE_URL = os.getenv("AD_DATABASE_URL") or f"sqlite:///{(DATA_DIR / 'ad_dataloop.db').as_posix()}"

# Agent 循环控制
MAX_STEPS = int(os.getenv("AD_MAX_STEPS") or "6")
TOOL_TIMEOUT_S = float(os.getenv("AD_TOOL_TIMEOUT_S") or "15")
SSE_HEARTBEAT_S = float(os.getenv("AD_SSE_HEARTBEAT_S") or "15")

# LLM 默认配置（前端可在设置面板覆盖）
DEFAULT_BASE_URL = os.getenv("AD_LLM_BASE_URL") or "https://api.openai.com/v1"
DEFAULT_MODEL = os.getenv("AD_LLM_MODEL") or "gpt-4o-mini"
DEFAULT_API_KEY = os.getenv("AD_LLM_API_KEY") or ""

# CORS
CORS_ORIGINS = [o.strip() for o in (os.getenv("AD_CORS_ORIGINS") or "*").split(",") if o.strip()]

# RAG 参数
RAG_TOP_K = int(os.getenv("AD_RAG_TOP_K") or "3")
RAG_MIN_SCORE = float(os.getenv("AD_RAG_MIN_SCORE") or "0.05")

# 数据接入：由真实路测平台 / 公开数据源拉取、Webhook 或文件导入提供，不再内置种子数据
ROADTEST_API_URL = (os.getenv("AD_ROADTEST_API_URL") or "").strip()
ROADTEST_API_TOKEN = (os.getenv("AD_ROADTEST_API_TOKEN") or "").strip()
ROADTEST_API_TIMEOUT_S = float(os.getenv("AD_ROADTEST_API_TIMEOUT_S") or "15")
# 定时拉取间隔（秒）；0 表示关闭定时同步，仅手动触发
ROADTEST_SYNC_INTERVAL_S = int(os.getenv("AD_ROADTEST_SYNC_INTERVAL_S") or "0")

# NHTSA SGO 公开事故数据源（无需鉴权）
NHTSA_ADS_URL = (os.getenv("AD_NHTSA_ADS_URL") or "https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/SGO-2021-01_Incident_Reports_ADS.csv").strip()
NHTSA_ADAS_URL = (os.getenv("AD_NHTSA_ADAS_URL") or "https://static.nhtsa.gov/odi/ffdd/sgo-2021-01/SGO-2021-01_Incident_Reports_ADAS.csv").strip()
NHTSA_TIMEOUT_S = float(os.getenv("AD_NHTSA_TIMEOUT_S") or "60")

# 仿真平台接入：配置了 AD_SIM_PLATFORM_URL 则向外部平台下发任务并通过回调回写结果；
# 未配置时自动使用内置规则化回放执行器（本地执行，结果同样回写工单）
SIM_PLATFORM_URL = (os.getenv("AD_SIM_PLATFORM_URL") or "").strip()
SIM_PLATFORM_TOKEN = (os.getenv("AD_SIM_PLATFORM_TOKEN") or "").strip()
SIM_PLATFORM_TIMEOUT_S = float(os.getenv("AD_SIM_PLATFORM_TIMEOUT_S") or "15")
SIM_CALLBACK_TOKEN = (os.getenv("AD_SIM_CALLBACK_TOKEN") or "").strip()
SIM_AUTO_DISPATCH = (os.getenv("AD_SIM_AUTO_DISPATCH") or "true").strip().lower() not in ("0", "false", "no")

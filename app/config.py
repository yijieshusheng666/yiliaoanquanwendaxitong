"""全局配置：路径、模型参数、安全提示文案。"""
import os
from pathlib import Path

from dotenv import load_dotenv

# 项目根目录（app/ 的上一级）
BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

# ---------- 路径 ----------
DATA_DIR = BASE_DIR / "data"
PDF_DIR = DATA_DIR / "pdfs"
TEXT_DIR = DATA_DIR / "texts"
INTERACTIONS_CSV = DATA_DIR / "interactions.csv"
TEST_SET_PATH = DATA_DIR / "test_set.json"
# 向量库存放路径必须为纯 ASCII：chroma-hnswlib(C++) 写 HNSW .bin 时无法处理中文路径。
# 单点定义索引根：版本化索引目录（{INDEX_ROOT}/chroma_v{n}）与旧链路回退目录必须同源，
# 否则 MANIFEST 丢失时会静默回退到另一个目录（可能是很久以前的陈旧索引）。
# 环境变量 INDEX_ROOT / CHROMA_DIR 任一设置即生效（Docker 部署指向容器内挂载路径）。
_INDEX_ROOT_DEFAULT = "D:/medsafe_index"
_index_root = os.getenv("INDEX_ROOT") or os.getenv("CHROMA_DIR") or _INDEX_ROOT_DEFAULT
INDEX_ROOT = Path(_index_root)
CHROMA_DIR = Path(os.getenv("CHROMA_DIR") or _index_root)
OUTPUT_DIR = BASE_DIR / "outputs"
LOG_FILE = OUTPUT_DIR / "run.log"
FEEDBACK_FILE = OUTPUT_DIR / "feedback.jsonl"
EVAL_REPORT = OUTPUT_DIR / "eval_report.json"

# ---------- 服务端口（统一来源，可用环境变量覆盖） ----------
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8000"))
UI_PORT = int(os.getenv("UI_PORT", "7860"))
API_BASE_URL = os.getenv("API_BASE_URL", f"http://127.0.0.1:{API_PORT}")

# ---------- 访问安全 / 请求边界（P1-07 / P2-09） ----------
# CORS 白名单：逗号分隔；默认仅本地前端开发/预览端口，禁止通配符
CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,"
        "http://localhost:8000,http://127.0.0.1:8000",
    ).split(",")
    if origin.strip()
]
MAX_QUESTION_CHARS = int(os.getenv("MAX_QUESTION_CHARS", "2000"))
MAX_HISTORY_MESSAGES = int(os.getenv("MAX_HISTORY_MESSAGES", "20"))
MAX_HISTORY_MESSAGE_LENGTH = int(os.getenv("MAX_HISTORY_MESSAGE_LENGTH", "2000"))
# 限流开关与初始策略（多实例部署需替换为共享存储，见 infrastructure/rate_limit.py）
RATE_LIMIT_ENABLED = os.getenv("RATE_LIMIT_ENABLED", "1") == "1"
CHAT_RATE_LIMIT_PER_MINUTE = int(os.getenv("CHAT_RATE_LIMIT_PER_MINUTE", "5"))
FEEDBACK_RATE_LIMIT_PER_MINUTE = int(os.getenv("FEEDBACK_RATE_LIMIT_PER_MINUTE", "5"))
LOGIN_RATE_LIMIT_PER_MINUTE = int(os.getenv("LOGIN_RATE_LIMIT_PER_MINUTE", "10"))

# ---------- 检索 ----------
# 嵌入模型：优先使用本地 models/bge-small-zh-v1.5（离线可用），否则走远程 BAAI/bge-small-zh-v1.5
LOCAL_EMBED_DIR = BASE_DIR / "models" / "bge-small-zh-v1.5"
_embed_env = os.getenv("EMBEDDING_MODEL", "")
if _embed_env and Path(_embed_env).is_dir():
    EMBEDDING_MODEL = _embed_env
elif (LOCAL_EMBED_DIR / "config.json").exists():
    EMBEDDING_MODEL = str(LOCAL_EMBED_DIR)
else:
    EMBEDDING_MODEL = "BAAI/bge-small-zh-v1.5"
COLLECTION_NAME = "drug_instructions"
TOP_K = int(os.getenv("TOP_K", "12"))
# 检索置信度门控：top-1 相关度低于该阈值时判定"未命中"，拒绝用低分噪声作答。
# 设为 0 关闭门控。bge 归一化后相关度落在 [0,1]，真实命中通常 >0.35。
MIN_RELEVANCE = float(os.getenv("MIN_RELEVANCE", "0.35"))
# 引用合法性校验：开启时回答的 [n] 引用必须锚定到来源药名且不越界；失败时降级提示。
STRICT_CITATION = os.getenv("STRICT_CITATION", "1") == "1"
# 分块：单个分块最大字符数，超长章节按句切分
CHUNK_MAX_CHARS = 500
# 重排：CrossEncoder（交叉编码器）对候选分块精排，比双塔向量更精准。
# 模型体积较大（bge-reranker-base ~1.1GB），需单独下载；默认关闭，缺失时透明回退原顺序。
RERANK_ENABLED = os.getenv("RERANK_ENABLED", "0") == "1"
LOCAL_RERANK_DIR = BASE_DIR / "models" / "bge-reranker-base"
_rerank_env = os.getenv("RERANK_MODEL", "")
if _rerank_env and Path(_rerank_env).is_dir():
    RERANK_MODEL = _rerank_env
elif (LOCAL_RERANK_DIR / "config.json").exists():
    RERANK_MODEL = str(LOCAL_RERANK_DIR)
else:
    RERANK_MODEL = "BAAI/bge-reranker-base"

# ---------- 大模型（OpenAI 兼容接口，国内大模型） ----------
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "https://api.deepseek.com/v1")
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-chat")
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0.2"))

# 备用模型：主模型限流/不可用时自动降级到它。
# 智谱的 flash 系列经常返回 429（错误码 1305「该模型当前访问量过大」），
# 实测 glm-4.7-flash 的限流比 4.5 紧得多。若无降级，用户提问会直接报错。
LLM_MODEL_FALLBACK = os.getenv("LLM_MODEL_FALLBACK", "").strip()

# 主模型遇到限流时的重试次数（指数退避）。
# 默认 1 次：智谱 flash 限流时重试往往是白等——连续 429 说明配额已满，
# 重试只会让用户多等一轮，不如尽快切到备用模型。
LLM_RETRY_TIMES = int(os.getenv("LLM_RETRY_TIMES", "1"))

# Agent 单次执行的总预算（秒）。
# ReAct 要跑多轮 LLM，每轮各自有超时；给整个执行加一个硬上限，
# 避免某一轮挂住导致整体无限拖长。
AGENT_TIMEOUT = int(os.getenv("AGENT_TIMEOUT", "90"))

# 单次 LLM 请求超时（秒）。
# 60s 太松（回答早就该出来了）、25s 太紧（长用药说明会被截断），取 45s。
LLM_TIMEOUT = int(os.getenv("LLM_TIMEOUT", "45"))

# 是否在线模式：有 API Key 走大模型，否则走确定性离线模板（演示/评测）
ONLINE_MODE = bool(LLM_API_KEY)

# ---------- 多轮对话 ----------
HISTORY_TURNS = int(os.getenv("HISTORY_TURNS", "3"))
# 列出全部治疗方案需要更长的回答空间
MAX_TOKENS = 2048

# ---------- 安全文案 ----------
EMERGENCY_RESPONSE = (
    "⚠️ 【紧急提醒】\n"
    "检测到您的问题可能涉及危及生命的急症情况。"
    "请立即拨打 **120 急救电话** 或前往最近医院的急诊科，不要等待！\n"
    "在等待救援期间：保持患者平卧、保持呼吸道通畅，切勿自行喂药或喂水。"
)
DISCLAIMER = "\n\n---\n*免责声明：以上内容仅供学习参考，不构成医疗建议。用药请遵医嘱，如有不适请及时就医。*"

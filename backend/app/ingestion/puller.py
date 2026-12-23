"""HTTP 拉取适配器：从真实路测平台接口获取接管记录。"""
import json
import urllib.request
from typing import Any, List

from ..config import ROADTEST_API_TIMEOUT_S, ROADTEST_API_TOKEN, ROADTEST_API_URL
from .normalizer import extract_records


def fetch_remote_records() -> List[Any]:
    """GET 配置的路测平台接口，返回原始记录列表。

    约定：接口返回 JSON 数组，或 {items|data|takeovers|records|results|list: [...]} 包裹结构。
    鉴权：配置了 AD_ROADTEST_API_TOKEN 时携带 Authorization: Bearer <token>。
    """
    if not ROADTEST_API_URL:
        raise RuntimeError("未配置 AD_ROADTEST_API_URL，无法拉取路测平台数据")
    req = urllib.request.Request(ROADTEST_API_URL, headers={"Accept": "application/json"})
    if ROADTEST_API_TOKEN:
        req.add_header("Authorization", f"Bearer {ROADTEST_API_TOKEN}")
    with urllib.request.urlopen(req, timeout=ROADTEST_API_TIMEOUT_S) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return extract_records(payload)

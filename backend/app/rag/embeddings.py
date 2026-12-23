"""轻量本地向量化：字符 n-gram 哈希嵌入（无需模型下载，开箱即用）。"""
import hashlib
import math
import re
from typing import List

import numpy as np

DIM = 512
TOKEN_RE = re.compile(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+")


def tokenize(text: str) -> List[str]:
    """中文字符 + 英文/数字单词切分。"""
    return [t.lower() for t in TOKEN_RE.findall(text)]


def _ngrams(tokens: List[str], n: int) -> List[str]:
    if len(tokens) < n:
        return tokens
    return ["".join(tokens[i:i + n]) for i in range(len(tokens) - n + 1)]


def embed(text: str) -> np.ndarray:
    """将文本映射为 L2 归一化的稠密向量。"""
    tokens = tokenize(text)
    vec = np.zeros(DIM, dtype=np.float32)
    features = tokens + _ngrams(tokens, 2)
    for feat in features:
        digest = hashlib.md5(feat.encode("utf-8")).digest()
        idx = int.from_bytes(digest[:4], "little") % DIM
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vec[idx] += sign
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom == 0:
        return 0.0
    return float(np.dot(a, b) / denom)


def vector_to_json(vec: np.ndarray) -> str:
    return ",".join(f"{x:.5f}" for x in vec.tolist())


def json_to_vector(text: str) -> np.ndarray:
    if not text:
        return np.zeros(DIM, dtype=np.float32)
    try:
        return np.array([float(x) for x in text.split(",") if x], dtype=np.float32)
    except ValueError:
        return np.zeros(DIM, dtype=np.float32)


def safe_sqrt(x: float) -> float:
    return math.sqrt(max(x, 0.0))

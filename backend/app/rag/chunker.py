"""文档分块：按 Markdown 二级/三级标题与条款号切分。"""
import re
from typing import List, Dict

# 匹配形如 "## 2. 环境条件 ODD" 或 "### 4.2 弱势交通参与者" 的标题
HEADING_RE = re.compile(r"^(#{2,4})\s+(.*)$")
# 匹配形如 "2.1 xxx" / "4.2.1 xxx" 的条款段落起始
CLAUSE_RE = re.compile(r"^(\d+(?:\.\d+)+)\s*(.*)$")


def chunk_markdown(content: str, max_chars: int = 420) -> List[Dict[str, str]]:
    """将 Markdown 文档切分为带条款号的块。

    返回: [{"clause": "4.2", "content": "..."}]
    """
    lines = content.splitlines()
    chunks: List[Dict[str, str]] = []
    current_section = ""
    current_clause = ""
    buffer: List[str] = []

    def flush():
        nonlocal buffer, current_clause
        text = "\n".join(buffer).strip()
        if text:
            chunks.append({
                "clause": current_clause or current_section or "正文",
                "content": text,
            })
        buffer = []
        current_clause = ""

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        heading = HEADING_RE.match(line)
        if heading:
            flush()
            current_section = heading.group(2).strip()
            continue
        clause = CLAUSE_RE.match(line)
        if clause:
            flush()
            current_clause = clause.group(1)
            buffer.append(line)
            continue
        buffer.append(line)
        # 单块超过上限时切分
        if len("\n".join(buffer)) >= max_chars:
            flush()

    flush()

    # 合并过短的块（避免碎片）
    merged: List[Dict[str, str]] = []
    for c in chunks:
        if merged and len(c["content"]) < 40:
            merged[-1]["content"] += "\n" + c["content"]
        else:
            merged.append(c)
    return merged

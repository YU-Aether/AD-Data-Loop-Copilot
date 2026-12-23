"""基于原生 openai SDK 的 LLM 客户端封装，兼容 OpenAI / DeepSeek / 通义千问 / Ollama。"""
from typing import Any, Dict, List, Optional

from openai import AsyncOpenAI

from ..config import DEFAULT_API_KEY, DEFAULT_BASE_URL, DEFAULT_MODEL
from ..db.schemas import LLMConfig


class LLMClient:
    """薄封装：统一 base_url / api_key / model，支持 Function Calling 流式增量。"""

    def __init__(self, config: Optional[LLMConfig] = None) -> None:
        cfg = config or LLMConfig()
        self.base_url = (cfg.base_url or DEFAULT_BASE_URL).strip()
        self.api_key = (cfg.api_key or DEFAULT_API_KEY or "ollama").strip()
        self.model = (cfg.model or DEFAULT_MODEL).strip()
        self._client = AsyncOpenAI(
            base_url=self.base_url,
            api_key=self.api_key,
            timeout=60.0,
            max_retries=1,
        )

    async def chat_stream(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Any:
        """发起流式 Chat Completions 请求，返回异步流对象。

        注意：Ollama 等部分兼容端点不支持 stream + tools 组合，调用方在异常时可回退非流式。
        """
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "stream": True,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        return await self._client.chat.completions.create(**kwargs)

    async def chat_once(
        self,
        messages: List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
    ) -> Any:
        """非流式调用（作为不支持 stream+tools 端点的回退）。"""
        kwargs: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "stream": False,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        return await self._client.chat.completions.create(**kwargs)

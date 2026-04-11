from __future__ import annotations

import json
from typing import Any, Callable

import httpx


class LLMClient:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model

    def is_configured(self) -> bool:
        return bool(self.api_key)

    async def complete(self, prompt: str) -> str | None:
        if not self.is_configured():
            return None

        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        }
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                return data["choices"][0]["message"]["content"]
        except Exception:
            return None

    async def complete_with_tools(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        tools: list[dict[str, Any]],
        tool_executor: Callable[[str, dict[str, Any]], str],
        max_rounds: int = 6,
    ) -> dict[str, Any] | None:
        if not self.is_configured():
            return None

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        trace: list[dict[str, Any]] = []

        for _ in range(max_rounds):
            payload = {
                "model": self.model,
                "messages": messages,
                "tools": tools,
                "tool_choice": "auto",
                "temperature": 0.2,
            }
            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }
            try:
                async with httpx.AsyncClient(timeout=30.0) as client:
                    response = await client.post(f"{self.base_url}/chat/completions", headers=headers, json=payload)
                    response.raise_for_status()
                    data = response.json()
            except Exception:
                return None

            try:
                choices = data.get("choices")
                if not isinstance(choices, list) or not choices:
                    return None
                message = choices[0].get("message")
                if not isinstance(message, dict):
                    return None
                tool_calls = message.get("tool_calls") or []
                if not isinstance(tool_calls, list):
                    return None
            except Exception:
                return None
            if not tool_calls:
                return {
                    "content": message.get("content"),
                    "trace": trace,
                }

            messages.append(
                {
                    "role": "assistant",
                    "content": message.get("content"),
                    "tool_calls": tool_calls,
                }
            )

            for tool_call in tool_calls:
                try:
                    function_call = tool_call.get("function")
                    tool_call_id = tool_call.get("id")
                    if not isinstance(function_call, dict) or not tool_call_id:
                        return None
                    tool_name = function_call.get("name")
                    if not isinstance(tool_name, str):
                        return None
                    arguments = self._parse_arguments(function_call.get("arguments", "{}"))
                    result = tool_executor(tool_name, arguments)
                except Exception:
                    return None
                trace.append({"tool": tool_name, "arguments": arguments})
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call_id,
                        "content": result,
                    }
                )

        return None

    @staticmethod
    def _parse_arguments(raw_arguments: str) -> dict[str, Any]:
        try:
            parsed = json.loads(raw_arguments)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
        return {}

    @staticmethod
    def build_prompt(symbol: str, question: str, evidence: list[str]) -> str:
        return json.dumps(
            {
                "role": "A股投研助手",
                "symbol": symbol,
                "question": question,
                "requirements": [
                    "严格按以下章节输出：核心结论、基本面、技术面、推荐建议、风险提示",
                    "结合基本面与技术面回答",
                    "输出推荐方向和买卖提示",
                    "强调不确定性与风险",
                ],
                "evidence": evidence,
            },
            ensure_ascii=False,
        )

    @staticmethod
    def build_tool_calling_system_prompt() -> str:
        return (
            "你是A股投研助手。优先通过工具获取事实，再输出最终答案。"
            "如果用户问题涉及基本面、技术面、推荐、风险、买卖点、催化剂、消息面或公告，请按需调用相关工具。"
            "最终回答必须严格按以下章节输出：核心结论、基本面、技术面、推荐建议、风险提示。"
            "回答必须谨慎，不要编造未通过工具获得的关键事实。"
        )

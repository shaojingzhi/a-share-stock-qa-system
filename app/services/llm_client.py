from __future__ import annotations

import json

import httpx


class LLMClient:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model

    async def complete(self, prompt: str) -> str | None:
        if not self.api_key:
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

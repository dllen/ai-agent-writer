from typing import List, Dict, Optional
from tenacity import retry, stop_after_attempt, wait_exponential
import os
from openai import OpenAI
from ..utils.logger import setup_logger


logger = setup_logger("llm")


class LLMManager:
    def __init__(self, models: List[Dict[str, str]]):
        # models: [{name, api_key, base_url}]
        self.models = []
        for m in models:
            api_key = _expand_env(m.get("api_key", ""))
            base_url = m.get("base_url")
            name = m.get("name")
            if api_key and name and base_url:
                self.models.append({"name": name, "api_key": api_key, "base_url": base_url})
        if not self.models:
            logger.warning("No valid models provided for LLMManager.")
        self.index = 0

    def _next_client(self) -> Optional[OpenAI]:
        if not self.models:
            return None
        m = self.models[self.index % len(self.models)]
        self.index += 1
        return OpenAI(api_key=m["api_key"], base_url=m["base_url"])  # OpenAI-compatible endpoints

    @retry(stop=stop_after_attempt(3), wait=wait_exponential(multiplier=1, min=1, max=8))
    def chat(self, prompt: str) -> str:
        # Try rotating through keys/providers
        attempts = len(self.models) or 1
        last_err = None
        for _ in range(attempts):
            client = self._next_client()
            if client is None:
                break
            try:
                m = self.models[(self.index - 1) % len(self.models)]
                resp = client.chat.completions.create(
                    model=m["name"],
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.7,
                )
                content = resp.choices[0].message.content
                if content:
                    return content.strip()
            except Exception as e:
                last_err = e
                logger.warning(f"LLM error with {m['name']}: {e}")
                continue
        if last_err:
            raise last_err
        return ""


def _expand_env(value: str) -> str:
    # Expand ${VAR} from environment or keep literal if not found
    if value.startswith("${") and value.endswith("}"):
        var = value[2:-1]
        return os.getenv(var, "")
    return value
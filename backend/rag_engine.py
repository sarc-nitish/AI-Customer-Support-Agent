from typing import Optional

from groq import Groq

from backend.config import GROQ_API_KEY, MODEL_NAME


class GroqEngine:
    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        allow_unconfigured: bool = False,
    ) -> None:
        self.api_key = api_key or GROQ_API_KEY
        self.model = model or MODEL_NAME
        if not self.api_key and not allow_unconfigured:
            raise ValueError("GROQ_API_KEY is not set in .env")
        self.client = Groq(api_key=self.api_key)

    def generate(self, prompt: str) -> str:
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.2,
        )
        return response.choices[0].message.content.strip()


def try_generate(prompt: str) -> Optional[str]:
    if not GROQ_API_KEY:
        return None
    try:
        engine = GroqEngine()
        return engine.generate(prompt)
    except Exception:
        return None


import requests


class AIProvider:
    def __init__(self):
        self.session = requests.Session()
        self.session.trust_env = False

        self.provider = "MyOllama"

        self.system_prompt = (
            "Você é o assistente de programação do MyIDE. "
            "Ajude a escrever, explicar e corrigir códigos. "
            "Responda no idioma do usuário."
        )

    def chat(self, prompt, code="", model=""):
        messages = [
            {
                "role": "system",
                "content": self.system_prompt
            },
            {
                "role": "user",
                "content": (
                    f"{prompt}\n\n"
                    f"Código atual:\n{code}"
                )
            }
        ]

        if self.provider == "MyOllama":
            response = self.session.post(
                "http://127.0.0.1:8080/v1/chat/completions",
                json={
                    "model": model or "myide-coder",
                    "messages": messages,
                    "temperature": 0.2,
                    "max_tokens": 1024,
                    "stream": False
                },
                timeout=300
            )

            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]

        elif self.provider == "Ollama":
            response = self.session.post(
                "http://127.0.0.1:11434/api/chat",
                json={
                    "model": model or "qwen2.5-coder:7b",
                    "messages": messages,
                    "stream": False,
                    "options": {
                        "num_ctx": 4096,
                        "temperature": 0.2
                    }
                },
                timeout=300
            )

            response.raise_for_status()
            return response.json()["message"]["content"]

        raise ValueError("Provedor desconhecido.")


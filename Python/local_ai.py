
import requests


class LocalAI:

    def __init__(self, provider="MyOllama", model=None):

        self.provider = provider.lower()

        self.session = requests.Session()
        self.session.trust_env = False

        if self.provider == "myollama":

            self.url = (
                "http://127.0.0.1:8080/v1/chat/completions"
            )

            self.model = model or "myide-coder"

        elif self.provider == "ollama":

            self.url = (
                "http://127.0.0.1:11434/api/chat"
            )

            self.model = model or "llama3.1:8b"

        else:

            raise ValueError("Motor de IA desconhecido.")

    def chat(self, messages, structured=True):

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False
        }

        # MyOllama Engine (llama.cpp)

        if self.provider == "myollama":

            payload.update({
                "temperature": 0.1,
                "max_tokens": 1536
            })

            if structured:

                payload["response_format"] = {
                    "type": "json_object"
                }

        # Ollama oficial

        else:

            if structured:

                payload["format"] = "json"

            payload["options"] = {
                "temperature": 0.1,
                "num_ctx": 4096,
                "num_predict": 1536
            }

        try:

            response = self.session.post(
                self.url,
                json=payload,
                timeout=(5, 300),
                allow_redirects=False
            )

            response.raise_for_status()

        except requests.exceptions.ConnectionError:

            raise RuntimeError(
                f"Não foi possível conectar ao {self.provider}. "
                "Verifique se o servidor está funcionando."
            )

        except requests.exceptions.Timeout:

            raise RuntimeError(
                "O modelo demorou demais para responder."
            )

        except requests.exceptions.HTTPError as error:

            raise RuntimeError(
                f"Erro da API: {error}\n"
                f"{response.text[:500]}"
            )

        data = response.json()

        if self.provider == "myollama":

            return data["choices"][0]["message"]["content"]

        return data["message"]["content"]


import argparse
from pathlib import Path

from agent import MyIDEAgent


def approve(message):

    print("\n" + "=" * 50)
    print("AUTORIZAÇÃO NECESSÁRIA")
    print("=" * 50)

    print(message)

    answer = input("\nAutorizar? (s/n): ")

    return answer.strip().lower() == "s"


def show_event(message):
    print(f"\n[MyIDE] {message}")


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--provider",
        choices=["MyOllama", "Ollama"],
        default="MyOllama"
    )

    parser.add_argument("--model", default=None)

    parser.add_argument(
        "--workspace",
        default=str(
            Path(__file__).resolve().parent / "workspace"
        )
    )

    args = parser.parse_args()

    agent = MyIDEAgent(
        workspace=args.workspace,
        provider=args.provider,
        model=args.model,
        approve=approve,
        on_event=show_event
    )

    print("=" * 50)
    print("          MyIDE Agent v1.0")
    print("=" * 50)
    print(f"Motor: {args.provider}")
    print(f"Modelo: {agent.ai.model}")
    print(f"Projeto: {agent.tools.workspace}")
    print("Processamento: LOCAL")
    print("\n/help - Comandos")
    print("/clear - Limpar histórico")
    print("/exit - Sair")

    while True:

        try:
            prompt = input("\nVocê > ").strip()

            if not prompt:
                continue

            if prompt == "/exit":
                break

            elif prompt == "/clear":
                agent.clear_history()
                print("Histórico limpo.")
                continue

            elif prompt == "/help":
                print("/exit  - Encerrar agente")
                print("/clear - Limpar histórico")
                print("/help  - Mostrar comandos")
                continue

            answer = agent.ask(prompt)

            print(f"\nMyIDE > {answer}")

        except (KeyboardInterrupt, EOFError):
            break

    print("\nMyIDE encerrado.")


if __name__ == "__main__":
    main()

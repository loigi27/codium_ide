# MyIDE

MyIDE é uma IDE para Windows escrita em Python com PySide6. Inclui editor com destaque de sintaxe e sugestões para Python, explorador de arquivos, terminal integrado e painel de IA local.

## Executável para Windows

[Baixe o MyIDE.exe para Windows x64](https://github.com/loigi27/codium_ide/releases/latest/download/MyIDE.exe), salve em uma pasta gravável e abra com um duplo clique. Para executar scripts pelo editor, instale o Python 3.12 e deixe `python.exe` disponível no PATH.

## Rodar pelo código-fonte

Instale o Python 3.12 para Windows. No PowerShell, a partir da raiz do repositório:

```powershell
cd Python
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-pro.txt
.\.venv\Scripts\python.exe myide_pro.py
```

Depois de instalar as dependências, também dá para abrir pelo arquivo `Python\Start_MyIDE.bat`.

## IA local

Para usar o servidor local integrado, extraia uma versão Windows do [llama.cpp](https://github.com/ggml-org/llama.cpp/releases) em `engine`, mantendo `llama-server.exe` e as DLLs juntos. Coloque um único modelo GGUF em `models`, como o Qwen2.5-Coder 1.5B Instruct Q4_K_M. Crie essas pastas ao lado do `MyIDE.exe` ou de `myide_pro.py`, conforme a versão que estiver usando. A IDE usa o endereço local `127.0.0.1:8080`.

## Gerar o executável

Com as dependências instaladas, rode a partir de `Python`:

```powershell
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\python.exe -m PyInstaller MyIDE.spec
```

O resultado fica em `Python\dist\MyIDE.exe`.

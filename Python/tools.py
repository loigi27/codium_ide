
import os
import sys
import platform
import subprocess
import shutil
import uuid
import difflib

from pathlib import Path, PureWindowsPath


class AgentTools:

    BLOCKED = {
        "engine", "models", "__pycache__",
        "node_modules", "credentials.json",
        "secrets.json", "id_rsa", "id_ed25519"
    }

    BLOCKED_EXTENSIONS = {
        ".pem", ".key", ".pfx", ".gguf",
        ".exe", ".dll", ".pyc"
    }

    def __init__(self, workspace, approve=None):
        self.workspace = Path(workspace).resolve()
        self.workspace.mkdir(parents=True, exist_ok=True)

        # Sem função de aprovação, nenhuma alteração é feita.
        self.approve = approve or (lambda message: False)

    def is_blocked(self, name):
        name = name.casefold()

        return (
            name.startswith(".")
            or name in self.BLOCKED
            or Path(name).suffix in self.BLOCKED_EXTENSIONS
        )

    def safe_path(self, path, allow_root=False):

        if not isinstance(path, str) or not path.strip():
            raise ValueError("Caminho inválido.")

        relative = Path(path)
        windows = PureWindowsPath(path)

        if (
            relative.is_absolute()
            or windows.is_absolute()
            or windows.drive
            or ":" in path
        ):
            raise PermissionError("Use caminhos relativos.")

        if path == "." and allow_root:
            return self.workspace

        if not relative.parts:
            raise PermissionError("Caminho inválido.")

        current = self.workspace

        for part in relative.parts:

            if part == ".." or self.is_blocked(part):
                raise PermissionError("Caminho bloqueado.")

            current = current / part

            if (
                current.is_symlink()
                or getattr(
                    current, "is_junction", lambda: False
                )()
            ):
                raise PermissionError("Links não permitidos.")

        target = current.resolve()

        if not target.is_relative_to(self.workspace):
            raise PermissionError("Acesso fora do projeto.")

        return target

    def list_files(self, path="."):

        root = self.safe_path(path, allow_root=True)

        if not root.is_dir():
            raise ValueError("Diretório inexistente.")

        result = []

        for folder, dirs, files in os.walk(root):

            dirs[:] = [
                d for d in dirs
                if not self.is_blocked(d)
                and not (Path(folder) / d).is_symlink()
                and not getattr(
                    Path(folder) / d,
                    "is_junction",
                    lambda: False
                )()
            ]

            for name in sorted(files):

                if self.is_blocked(name):
                    continue

                file = Path(folder) / name

                if file.is_symlink():
                    continue

                result.append(
                    str(file.relative_to(self.workspace))
                )

                if len(result) >= 80:
                    return "\n".join(result)

        return "\n".join(result) or "Projeto vazio."

    def read_file(self, path):

        target = self.safe_path(path)

        if not target.is_file():
            raise FileNotFoundError(path)

        with target.open("rb") as file:
            data = file.read(16001)

        if b"\x00" in data:
            raise ValueError("Arquivo binário não suportado.")

        text = data[:16000].decode("utf-8", errors="replace")

        if len(data) > 16000:
            text += "\n[Conteúdo truncado]"

        return text

    def create_file(self, path, content):

        target = self.safe_path(path)

        if target.exists():
            raise FileExistsError(path)

        if not target.parent.is_dir():
            raise ValueError("Crie a pasta de destino primeiro.")

        if not self.approve(
            f"CRIAR: {target}\n\n{content}"
        ):
            return "Operação recusada."

        with target.open("x", encoding="utf-8") as file:
            file.write(content)

        return f"Arquivo criado: {path}"

    def edit_file(self, path, old, new):

        target = self.safe_path(path)

        if not old:
            raise ValueError("Trecho original vazio.")

        if target.stat().st_size > 256000:
            raise ValueError("Arquivo grande demais para edição.")

        original = target.read_text(encoding="utf-8")

        if original.count(old) != 1:
            raise ValueError(
                "O trecho original deve aparecer exatamente uma vez."
            )

        updated = original.replace(old, new, 1)

        diff = "\n".join(
            difflib.unified_diff(
                original.splitlines(),
                updated.splitlines(),
                fromfile=path,
                tofile=path,
                lineterm=""
            )
        )

        if not self.approve(f"EDITAR: {target}\n\n{diff}"):
            return "Operação recusada."

        if target.read_text(encoding="utf-8") != original:
            raise RuntimeError("O arquivo mudou durante a aprovação.")

        temporary = target.parent / (
            f".myide-{uuid.uuid4().hex}.tmp"
        )

        try:
            with temporary.open("x", encoding="utf-8") as file:
                file.write(updated)

            os.replace(temporary, target)

        finally:
            temporary.unlink(missing_ok=True)

        return f"Arquivo atualizado: {path}"

    def delete_file(self, path):

        target = self.safe_path(path)

        if not target.is_file():
            raise ValueError("Somente arquivos podem ser removidos.")

        if not self.approve(
            f"MOVER PARA RECUPERACAO: {target}"
        ):
            return "Operação recusada."

        backup = self.workspace / ".myide-backups"

        if (
            backup.is_symlink()
            or getattr(backup, "is_junction", lambda: False)()
        ):
            raise PermissionError("Pasta de recuperação inválida.")

        backup.mkdir(exist_ok=True)

        destination = backup / (
            f"{uuid.uuid4().hex}_{target.name}"
        )

        shutil.move(str(target), str(destination))

        return f"Arquivo recuperável em: {destination}"

    def create_folder(self, path):

        target = self.safe_path(path)

        if not self.approve(f"CRIAR PASTA: {target}"):
            return "Operação recusada."

        target.mkdir(parents=True, exist_ok=True)

        return f"Pasta criada: {path}"

    def search_code(self, query):

        if not query.strip():
            raise ValueError("Pesquisa vazia.")

        results = []

        for path in self.list_files().splitlines():

            try:
                content = self.read_file(path)

                for number, line in enumerate(
                    content.splitlines(), start=1
                ):

                    if query.casefold() in line.casefold():
                        results.append(
                            f"{path}:{number}: {line[:300]}"
                        )

                    if len(results) >= 30:
                        return "\n".join(results)

            except (OSError, ValueError):
                continue

        return "\n".join(results) or "Nenhum resultado."

    def get_system_info(self):

        return (
            f"Sistema: {platform.system()}\n"
            f"Arquitetura: {platform.machine()}\n"
            f"Threads lógicas: {os.cpu_count()}\n"
            f"Python: {platform.python_version()}"
        )

    def git_status(self):

        if not shutil.which("git"):
            return "Git não encontrado."

        result = subprocess.run(
            [
                "git", "--no-optional-locks",
                "-c", "core.fsmonitor=false",
                "status", "--short"
            ],
            cwd=self.workspace,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=10,
            shell=False
        )

        return (
            result.stdout.strip()
            or result.stderr.strip()
            or "Sem alterações."
        )

    def run_python(self, path):

        target = self.safe_path(path)

        if target.suffix.lower() != ".py":
            raise ValueError("Somente arquivos Python.")

        if not target.is_file():
            raise FileNotFoundError(path)

        if not self.approve(
            f"EXECUTAR: {target}\n"
            "O código terá as permissões do usuário.\n"
            "Revise o arquivo antes de autorizar."
        ):
            return "Execução recusada."

        result = subprocess.run(
            [__import__('runtime_paths').python_executable(), str(target)],
            cwd=self.workspace,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            text=True,
            errors="replace",
            timeout=20,
            shell=False
        )

        return (
            f"Exit code: {result.returncode}\n"
            f"Output:\n{result.stdout[:3000]}\n"
            f"Errors:\n{result.stderr[:3000]}"
        )

    def run_terminal(self, command):

        return (
            "Execução automática de comandos desativada.\n"
            f"Comando sugerido: {command}"
        )

    def execute(self, tool, arguments):

        allowed = {
            "list_files": self.list_files,
            "read_file": self.read_file,
            "create_file": self.create_file,
            "edit_file": self.edit_file,
            "delete_file": self.delete_file,
            "create_folder": self.create_folder,
            "search_code": self.search_code,
            "get_system_info": self.get_system_info,
            "git_status": self.git_status,
            "run_python": self.run_python,
            "run_terminal": self.run_terminal
        }

        if tool not in allowed:
            raise ValueError("Ferramenta não autorizada.")

        if not isinstance(arguments, dict):
            raise ValueError("Argumentos inválidos.")

        if not all(
            isinstance(k, str) and isinstance(v, str)
            for k, v in arguments.items()
        ):
            raise ValueError("Argumentos devem ser texto.")

        return allowed[tool](**arguments)

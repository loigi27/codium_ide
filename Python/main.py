
import sys

from pathlib import Path
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QFont, QAction
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QPlainTextEdit,
    QWidget,
    QVBoxLayout,
    QSplitter,
    QComboBox,
    QPushButton,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMessageBox
)

from ai import AIProvider


class AIWorker(QThread):

    result = Signal(str)

    def __init__(self, provider, prompt, code, model):
        super().__init__()

        self.provider = provider
        self.prompt = prompt
        self.code = code
        self.model = model

    def run(self):
        try:
            ai = AIProvider()
            ai.provider = self.provider

            response = ai.chat(
                self.prompt,
                self.code,
                self.model
            )

            self.result.emit(response)

        except Exception as error:
            self.result.emit(f"Erro: {error}")


class MyIDE(QMainWindow):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("MyIDE - Local AI")
        self.resize(1250, 750)

        self.current_file = None
        self.worker = None

        self.editor = QPlainTextEdit()
        self.editor.setFont(QFont("Consolas", 12))
        self.editor.setPlaceholderText(
            "# Comece a programar..."
        )

        self.provider = QComboBox()
        self.provider.addItems(["MyOllama", "Ollama"])

        self.model = QLineEdit("myide-coder")

        self.provider.currentTextChanged.connect(
            self.change_provider
        )

        self.chat = QPlainTextEdit()
        self.chat.setReadOnly(True)

        self.prompt = QPlainTextEdit()
        self.prompt.setPlaceholderText(
            "Pergunte à IA sobre seu código..."
        )
        self.prompt.setMaximumHeight(100)

        self.send_button = QPushButton("Enviar para IA local")
        self.send_button.clicked.connect(self.send_message)

        panel = QWidget()
        layout = QVBoxLayout(panel)

        layout.addWidget(QLabel("MYIDE AI"))
        layout.addWidget(QLabel("Motor de IA"))
        layout.addWidget(self.provider)
        layout.addWidget(QLabel("Modelo"))
        layout.addWidget(self.model)
        layout.addWidget(self.chat)
        layout.addWidget(self.prompt)
        layout.addWidget(self.send_button)

        splitter = QSplitter()
        splitter.addWidget(self.editor)
        splitter.addWidget(panel)
        splitter.setSizes([850, 400])

        self.setCentralWidget(splitter)

        self.create_menu()

        self.statusBar().showMessage(
            "Modo local | MyOllama"
        )

        self.setStyleSheet("""
            QMainWindow, QWidget {
                background: #18181b;
                color: #e4e4e7;
            }

            QPlainTextEdit, QLineEdit, QComboBox {
                background: #111113;
                color: #eeeeee;
                border: 1px solid #333338;
                border-radius: 5px;
                padding: 8px;
                selection-background-color: #315eb8;
            }

            QPushButton {
                background: #315eb8;
                color: white;
                border: none;
                border-radius: 5px;
                padding: 10px;
            }

            QPushButton:hover {
                background: #4278dc;
            }

            QPushButton:disabled {
                background: #414145;
            }
        """)

    def create_menu(self):
        menu = self.menuBar().addMenu("Arquivo")

        open_action = QAction("Abrir", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.open_file)

        save_action = QAction("Salvar", self)
        save_action.setShortcut("Ctrl+S")
        save_action.triggered.connect(self.save_file)

        menu.addAction(open_action)
        menu.addAction(save_action)

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self)

        if path:
            try:
                self.editor.setPlainText(
                    Path(path).read_text(encoding="utf-8")
                )
                self.current_file = path
                self.setWindowTitle(f"MyIDE - {path}")

            except Exception as error:
                QMessageBox.warning(self, "Erro", str(error))

    def save_file(self):

        if not self.current_file:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Salvar arquivo",
                "",
                "Python (*.py);;Todos os arquivos (*)"
            )

            if not path:
                return

            self.current_file = path

        try:
            Path(self.current_file).write_text(
                self.editor.toPlainText(),
                encoding="utf-8"
            )

            self.statusBar().showMessage(
                "Arquivo salvo", 3000
            )

        except Exception as error:
            QMessageBox.warning(self, "Erro", str(error))

    def change_provider(self, provider):

        if provider == "Ollama":
            self.model.setText("llama3.1:8b")
        else:
            self.model.setText("myide-coder")

        self.statusBar().showMessage(
            f"Modo local | {provider}"
        )

    def send_message(self):

        prompt = self.prompt.toPlainText().strip()

        if not prompt:
            return

        self.chat.appendPlainText(f"Você:\n{prompt}\n")
        self.prompt.clear()

        self.send_button.setEnabled(False)
        self.send_button.setText("Gerando resposta...")

        self.worker = AIWorker(
            self.provider.currentText(),
            prompt,
            self.editor.toPlainText(),
            self.model.text()
        )

        self.worker.result.connect(self.receive_message)
        self.worker.finished.connect(self.enable_chat)
        self.worker.start()

    def receive_message(self, response):
        self.chat.appendPlainText(
            f"MyIDE AI:\n{response}\n"
        )

    def enable_chat(self):
        self.send_button.setEnabled(True)
        self.send_button.setText("Enviar para IA local")

    def closeEvent(self, event):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(
                self, "MyIDE", "A IA ainda está gerando."
            )
            event.ignore()
        else:
            event.accept()


if __name__ == "__main__":

    app = QApplication(sys.argv)
    window = MyIDE()
    window.show()

    sys.exit(app.exec())
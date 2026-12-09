"""User-operated Windows pseudoterminal; not exposed to the AI agent."""
import os
import shutil
import threading
from visual_theme import icon
from PySide6.QtCore import Qt, Signal, QTimer, QSize
from PySide6.QtGui import QFont, QTextCursor, QIcon
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QComboBox, QLabel, QToolButton


class TerminalView(QPlainTextEdit):
    received = Signal(int, str)
    ended = Signal(int, str)

    def __init__(self):
        super().__init__()
        self.proc = None
        self.generation = 0
        self.screen = None
        self.stream = None
        self.setReadOnly(True)
        self.setFont(QFont('Consolas', 11))
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.received.connect(self.feed)
        self.ended.connect(self.finished)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.render)
        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.resize_terminal)
        self.setPlainText('Use New Terminal para abrir uma sessão.')

    def dimensions(self):
        fm = self.fontMetrics()
        return max(5, self.viewport().height() // fm.lineSpacing()), max(20, self.viewport().width() // max(1, fm.horizontalAdvance('M')) - 1)

    def start(self, cwd, shell, focus=True):
        if self.proc is not None:
            return
        try:
            from winpty import PtyProcess
            import pyte
            exe = shutil.which(shell)
            if not exe:
                raise FileNotFoundError(shell)
            rows, cols = self.dimensions()
            self.screen = pyte.HistoryScreen(cols, rows, history=2000)
            self.stream = pyte.Stream(self.screen)
            args = [exe] if shell.lower() == 'cmd.exe' else [exe, '-NoLogo', '-NoProfile']
            env = dict(os.environ)
            env['TERM'] = 'xterm'
            proc = PtyProcess.spawn(args, cwd=str(cwd), env=env, dimensions=(rows, cols))
            self.proc = proc
            self.generation += 1
            generation = self.generation
            self.render()
            if focus: self.setFocus()
            threading.Thread(target=self.reader, args=(proc, generation), daemon=True).start()
        except Exception as exc:
            self.setPlainText('Não foi possível iniciar o terminal: ' + str(exc) + '\nInstale pywinpty e pyte na .venv do MyIDE.')

    def reader(self, proc, generation):
        reason = 'Sessão encerrada.'
        try:
            while True:
                chunk = proc.read(4096)
                if not chunk:
                    break
                self.received.emit(generation, chunk)
        except EOFError:
            pass
        except Exception as exc:
            reason = str(exc)
        finally:
            try:
                self.ended.emit(generation, reason)
            except RuntimeError:
                pass

    def feed(self, generation, text):
        if generation != self.generation or self.stream is None:
            return
        self.stream.feed(text)
        if not self.timer.isActive():
            self.timer.start(35)

    def render(self):
        if self.screen is None:
            return
        # First-pass ANSI emulator: text, cursor and scrollback, no ANSI colors yet.
        self.setPlainText('\n'.join(self.screen.display))
        row = min(self.screen.cursor.y, self.document().blockCount()-1)
        block = self.document().findBlockByNumber(row)
        cursor = QTextCursor(block)
        cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.MoveAnchor, min(self.screen.cursor.x, len(block.text())))
        self.setTextCursor(cursor)

    def finished(self, generation, reason):
        if generation != self.generation:
            return
        self.render()
        self.stop()
        self.appendPlainText('\n[' + reason + ']')

    def stop(self):
        proc, self.proc = self.proc, None
        self.generation += 1
        self.timer.stop()
        if proc is not None:
            try:
                proc.close(force=True)
            except Exception as exc:
                self.appendPlainText('\n[Erro ao fechar: ' + str(exc) + ']')

    def send(self, data):
        if self.proc is not None:
            try:
                self.proc.write(data)
            except Exception as exc:
                self.appendPlainText('\n[Erro: ' + str(exc) + ']')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'resize_timer'):
            self.resize_timer.start(100)

    def resize_terminal(self):
        if self.proc is None:
            return
        rows, cols = self.dimensions()
        try:
            self.proc.setwinsize(rows, cols)
            self.screen.resize(lines=rows, columns=cols)
            self.render()
        except Exception:
            pass

    def keyPressEvent(self, event):
        if self.proc is None:
            return super().keyPressEvent(event)
        k, m = event.key(), event.modifiers()
        ctrl = bool(m & Qt.KeyboardModifier.ControlModifier)
        shift = bool(m & Qt.KeyboardModifier.ShiftModifier)
        if ctrl and shift and k == Qt.Key.Key_C:
            self.copy(); return
        if ctrl and shift and k == Qt.Key.Key_V:
            value = QApplication.clipboard().text()
            # Never paste newlines as unreviewed shell commands.
            self.send(value.replace('\r', '').replace('\n', ' ')); return
        if shift and k in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            (self.screen.prev_page if k == Qt.Key.Key_PageUp else self.screen.next_page)()
            self.render(); return
        mapping = {Qt.Key.Key_Return:'\r', Qt.Key.Key_Enter:'\r', Qt.Key.Key_Backspace:'\x7f', Qt.Key.Key_Tab:'\t', Qt.Key.Key_Escape:'\x1b', Qt.Key.Key_Up:'\x1b[A', Qt.Key.Key_Down:'\x1b[B', Qt.Key.Key_Right:'\x1b[C', Qt.Key.Key_Left:'\x1b[D', Qt.Key.Key_Home:'\x1b[H', Qt.Key.Key_End:'\x1b[F', Qt.Key.Key_Delete:'\x1b[3~'}
        if ctrl and Qt.Key.Key_A <= k <= Qt.Key.Key_Z:
            self.send(chr(k - Qt.Key.Key_A + 1))
        elif k in mapping:
            self.send(mapping[k])
        elif event.text():
            self.send(event.text())


class TerminalPanel(QWidget):
    def __init__(self, workspace):
        super().__init__()
        self.workspace = workspace
        self.view = TerminalView()
        self.shell = QComboBox()
        self.shell.addItems(['powershell.exe', 'cmd.exe'])
        if shutil.which('pwsh.exe'):
            self.shell.addItem('pwsh.exe')
        new = QToolButton(); new.setIcon(icon('plus')); new.setIconSize(QSize(16,16)); new.setToolTip('New / Restart terminal')
        new.clicked.connect(self.restart)
        stop = QToolButton(); stop.setIcon(icon('stop')); stop.setIconSize(QSize(16,16)); stop.setToolTip('Close terminal session')
        stop.clicked.connect(self.view.stop)
        bar = QHBoxLayout()
        label = QLabel('Shell'); label.setObjectName('mutedLabel'); bar.addWidget(label)
        bar.addStretch()
        bar.addWidget(self.shell)
        bar.addWidget(new)
        bar.addWidget(stop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8,3,8,4); layout.setSpacing(3)
        layout.addLayout(bar)
        layout.addWidget(self.view)

    def start(self, focus=True):
        self.view.start(self.workspace(), self.shell.currentText(), focus=focus)

    def restart(self):
        self.stop()
        self.start()

    def stop(self):
        self.view.stop()

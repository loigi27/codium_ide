"""Own only the llama-server launched by this MyIDE window."""
import json
import time
from pathlib import Path

HOST = '127.0.0.1'
PORT = 8080
ALIAS = 'myide-coder'
DEFAULT_MODEL = 'qwen2.5-coder-1.5b-instruct-q4_k_m.gguf'
HEALTH_URL = f'http://{HOST}:{PORT}/health'


def launch_spec(root):
    root = Path(root).resolve()
    exe = root / 'engine' / 'llama-server.exe'
    if not exe.is_file():
        raise FileNotFoundError(f'Executável não encontrado: {exe}')
    model = root / 'models' / DEFAULT_MODEL
    if not model.is_file():
        models = sorted((root / 'models').glob('*.gguf'))
        if len(models) != 1:
            raise FileNotFoundError(f'Coloque {DEFAULT_MODEL} (ou um único GGUF) em {root / "models"}.')
        model = models[0]
    return exe, ['-m', str(model), '--host', HOST, '--port', str(PORT),
                 '--alias', ALIAS, '-c', '4096', '-ngl', '0', '-t', '4']


def health_status(status, body):
    try:
        data = json.loads(body)
    except (ValueError, TypeError, UnicodeError):
        return 'invalid'
    if not isinstance(data, dict):
        return 'invalid'
    if status == 200 and data.get('status') == 'ok':
        return 'ready'
    if status == 503:
        error = data.get('error', {})
        if isinstance(error, dict) and 'loading' in str(error.get('message', '')).lower():
            return 'loading'
        if 'loading' in str(data.get('status', '')).lower():
            return 'loading'
    return 'invalid'


# Keep the configuration and response parser independently testable without Qt.
try:
    from PySide6.QtCore import QObject, QProcess, QTimer, QUrl, QIODevice, Signal
    from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply, QNetworkProxy
except ImportError:
    QObject = None

if QObject is not None:
    class LlamaServerManager(QObject):
        changed = Signal(str)
        ready = Signal()
        failed = Signal(str)
        def __init__(self, root, parent=None):
            super().__init__(parent)
            self.root = Path(root).resolve()
            self.state = 'stopped'
            self.deadline = 0
            self.reply = None
            self.attempted_launch = False
            self.process = QProcess(self)
            self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
            self.process.finished.connect(self._finished)
            self.process.errorOccurred.connect(self._process_error)
            self.network = QNetworkAccessManager(self)
            self.network.setProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))
            self.timer = QTimer(self)
            self.timer.setInterval(500)
            self.timer.timeout.connect(self._probe)
            self.log_path = self.root / 'logs' / 'llama-server.log'

        @property
        def owned(self):
            return self.process.state() != QProcess.ProcessState.NotRunning

        @property
        def checking(self):
            return self.state in ('checking', 'starting')

        def _state(self, state):
            self.state = state
            self.changed.emit(state)

        def ensure_ready(self):
            if self.checking or self.state == 'stopping':
                return
            self.attempted_launch = self.owned
            self.deadline = time.monotonic() + 180
            self._state('checking')
            self.timer.start()
            self._probe()

        def _probe(self):
            if not self.checking:
                return
            if time.monotonic() >= self.deadline:
                self._fail('O modelo não ficou pronto em 180 segundos.')
                return
            if self.reply is not None:
                return
            request = QNetworkRequest(QUrl(HEALTH_URL))
            request.setTransferTimeout(1500)
            request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                                 QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
            reply = self.network.get(request)
            self.reply = reply
            reply.finished.connect(lambda r=reply: self._response(r))

        def _response(self, reply):
            if reply is not self.reply:
                reply.deleteLater()
                return
            self.reply = None
            status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
            body = bytes(reply.readAll())
            error = reply.error()
            reply.deleteLater()
            if not self.checking:
                return
            if health_status(status, body) == 'ready':
                self.timer.stop()
                self._state('running' if self.owned else 'external')
                self.ready.emit()
                return
            if health_status(status, body) == 'loading':
                self._state('starting')
                return
            if error == QNetworkReply.NetworkError.ConnectionRefusedError:
                if not self.owned and not self.attempted_launch:
                    self._launch()
                elif not self.owned:
                    self._fail('O llama-server encerrou antes de ficar pronto.')
                return
            if status is not None:
                self._fail('A porta 8080 respondeu, mas não parece ser um llama-server compatível.')
            # Network timeouts during model initialization are retried until the deadline.

        def _launch(self):
            self.attempted_launch = True
            try:
                exe, args = launch_spec(self.root)
                self.log_path.parent.mkdir(parents=True, exist_ok=True)
                self.process.setWorkingDirectory(str(exe.parent))
                self.process.setProgram(str(exe))
                self.process.setArguments(args)
                self.process.setStandardOutputFile(str(self.log_path), QIODevice.OpenModeFlag.Truncate)
                self._state('starting')
                self.process.start()
            except Exception as exc:
                self._fail(str(exc))

        def _abort_probe(self):
            self.timer.stop()
            reply, self.reply = self.reply, None
            if reply is not None:
                reply.abort()

        def stop(self, wait=False):
            self._abort_probe()
            if self.owned:
                self._state('stopping')
                self.process.kill()
                if wait and self.owned:
                    self.process.waitForFinished(3000)
                if not self.owned and self.state == 'stopping':
                    self._state('stopped')
            else:
                self._state('stopped')
            return not self.owned

        def _fail(self, message):
            self._abort_probe()
            self._state('error')
            if self.owned:
                self.process.kill()
            self.failed.emit(f'{message}\nLog: {self.log_path}')

        def _finished(self, code, status):
            if self.state == 'stopping':
                self._state('stopped')
            elif self.state not in ('stopped', 'error'):
                self._fail(f'llama-server encerrou (código {code}).')
            else:
                self.changed.emit(self.state)

        def _process_error(self, error):
            if self.state not in ('stopped', 'stopping', 'error'):
                self._fail(self.process.errorString())

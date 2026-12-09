"""Base window for MyIDE Pro; independent from legacy main.py."""
import sys
import threading
import codecs
from pathlib import Path
from PySide6.QtCore import Qt, QThread, Signal, QProcess
from PySide6.QtGui import QAction, QFont, QTextCursor
from PySide6.QtWidgets import QFileSystemModel
from PySide6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QSplitter, QTreeView, QTabWidget, QPlainTextEdit, QLineEdit, QPushButton, QLabel, QComboBox, QFileDialog, QMessageBox, QToolBar, QDialog, QDialogButtonBox)
from editor import CodeEditor
from agent import MyIDEAgent
from local_ai import LocalAI

from runtime_paths import app_root, python_executable
BASE_DIR = app_root()

class AIWorker(QThread):
    message = Signal(str)
    approval_requested = Signal(str)
    result = Signal(str, object)

    def __init__(self, workspace, provider, model, mode, prompt, code, history):
        super().__init__()
        self.workspace, self.provider, self.model = workspace, provider, model
        self.mode, self.prompt, self.code, self.history = mode, prompt, code, history
        self.approval_event = threading.Event()
        self.approved = False

    def request_approval(self, message):
        self.approval_event.clear()
        self.approved = False
        if self.isInterruptionRequested():
            return False
        self.approval_requested.emit(message)
        self.approval_event.wait()
        return self.approved and not self.isInterruptionRequested()

    def respond_to_approval(self, approved):
        self.approved = approved
        self.approval_event.set()

    def run(self):
        try:
            if self.mode == 'Agent':
                agent = MyIDEAgent(self.workspace, provider=self.provider, model=self.model, approve=self.request_approval, on_event=self.message.emit)
                agent.history = self.history.copy()
                answer = agent.ask(self.prompt)
                self.result.emit(answer, agent.history)
            else:
                ai = LocalAI(self.provider, self.model)
                messages = [{'role':'system','content':'You are MyIDE, a local coding assistant. Explain and improve code. Do not call tools. Reply in the user language.'}, *self.history[-4:], {'role':'user','content': self.prompt[:2500]+'\n\nCurrent code:\n'+self.code[:4000]}]
                answer = ai.chat(messages, structured=False)
                history = self.history + [{'role':'user','content':self.prompt[:1500]},{'role':'assistant','content':answer[:1500]}]
                self.result.emit(answer, history[-4:])
        except Exception as exc:
            self.result.emit(f'Erro: {exc}', self.history)

class MyIDE(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1450, 850)
        self.workspace = BASE_DIR / 'workspace'
        self.workspace.mkdir(exist_ok=True)
        self.workspace = self.workspace.resolve()
        self.worker = None
        self.histories = {}
        self.history_key = None
        self.actions = []
        self.setup_process()
        self.setup_interface()
        self.setup_menu()
        self.setup_theme()
        self.set_workspace(self.workspace)
        self.update_controls()

    def setup_interface(self):
        self.file_model = QFileSystemModel(self)
        self.file_model.setReadOnly(True)
        self.tree = QTreeView()
        self.tree.setModel(self.file_model)
        self.tree.setHeaderHidden(True)
        for column in range(1,4): self.tree.hideColumn(column)
        self.tree.doubleClicked.connect(self.open_from_tree)
        self.project_label = QLabel('EXPLORER')
        self.new_button = QPushButton('+')
        self.new_button.clicked.connect(self.new_file)
        self.folder_button = QPushButton('Open Folder')
        self.folder_button.clicked.connect(self.open_workspace)
        header = QHBoxLayout(); header.addWidget(self.project_label); header.addStretch(); header.addWidget(self.new_button)
        explorer = QWidget(); layout = QVBoxLayout(explorer)
        layout.addLayout(header); layout.addWidget(self.folder_button); layout.addWidget(self.tree)
        self.tabs = QTabWidget(); self.tabs.setTabsClosable(True); self.tabs.setMovable(True); self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self.update_status)
        self.output = QPlainTextEdit(); self.output.setReadOnly(True); self.output.setFont(QFont('Consolas',11))
        self.output.document().setMaximumBlockCount(3000)
        self.console_input = QLineEdit(); self.console_input.setPlaceholderText('Entrada do programa Python...'); self.console_input.returnPressed.connect(self.send_console_input)
        self.stop_button = QPushButton('Stop'); self.stop_button.clicked.connect(self.stop_program)
        self.clear_output = QPushButton('Clear'); self.clear_output.clicked.connect(self.output.clear)
        header = QHBoxLayout(); header.addWidget(QLabel('OUTPUT')); header.addStretch(); header.addWidget(self.clear_output); header.addWidget(self.stop_button)
        console = QWidget(); layout = QVBoxLayout(console); layout.addLayout(header); layout.addWidget(self.output); layout.addWidget(self.console_input)
        center = QSplitter(Qt.Orientation.Vertical); center.addWidget(self.tabs); center.addWidget(console)
        self.provider = QComboBox(); self.provider.addItems(['MyOllama','Ollama']); self.provider.currentTextChanged.connect(self.change_provider)
        self.model = QLineEdit('myide-coder')
        self.mode = QComboBox(); self.mode.addItems(['Ask','Agent'])
        self.ai_chat = QPlainTextEdit(); self.ai_chat.setReadOnly(True); self.ai_chat.document().setMaximumBlockCount(3000); self.ai_chat.setPlaceholderText('MyIDE AI — assistente local')
        self.prompt = QPlainTextEdit(); self.prompt.setPlaceholderText('Ask anything...'); self.prompt.setMaximumHeight(120)
        self.send_button = QPushButton('Send'); self.send_button.clicked.connect(self.send_ai)
        self.clear_chat_button = QPushButton('New Chat'); self.clear_chat_button.clicked.connect(self.clear_chat)
        panel = QWidget(); layout = QVBoxLayout(panel)
        for w in [QLabel('MYIDE AI'),QLabel('Motor de IA'),self.provider,QLabel('Modelo'),self.model,QLabel('Modo'),self.mode,self.clear_chat_button,self.ai_chat,self.prompt,self.send_button]: layout.addWidget(w)
        split = QSplitter(Qt.Orientation.Horizontal); split.addWidget(explorer); split.addWidget(center); split.addWidget(panel); split.setSizes([230,850,370]); split.setStretchFactor(1,1)
        self.setCentralWidget(split)

    def add_action(self, menu, title, shortcut, callback):
        action = QAction(title,self)
        if shortcut: action.setShortcut(shortcut)
        action.triggered.connect(callback); menu.addAction(action); self.actions.append(action)
        return action

    def setup_menu(self):
        menu = self.menuBar().addMenu('File')
        for title, shortcut, fn in [('New File','Ctrl+N',self.new_file),('Open File','Ctrl+O',self.open_file_dialog),('Open Folder','Ctrl+Shift+O',self.open_workspace)]: self.add_action(menu,title,shortcut,fn)
        self.save_action = self.add_action(menu,'Save','Ctrl+S',self.save_current)
        self.add_action(menu,'Save All','Ctrl+Shift+S',self.save_all)
        edit = self.menuBar().addMenu('Edit')
        for title, op in [('Undo','undo'),('Redo','redo'),('Cut','cut'),('Copy','copy'),('Paste','paste')]: self.add_action(edit,title,None,lambda checked=False,op=op:self.editor_operation(op))
        run = self.menuBar().addMenu('Run'); self.run_action = self.add_action(run,'Run Python','F5',self.run_program)
        toolbar = QToolBar('MyIDE',self); toolbar.setMovable(False); self.addToolBar(toolbar); toolbar.addAction(self.save_action); toolbar.addAction(self.run_action)

    def editor_operation(self, op):
        e = self.tabs.currentWidget()
        if e: getattr(e,op)()

    def project_path(self,path):
        p = Path(path).resolve()
        if not p.is_relative_to(self.workspace): raise PermissionError('Arquivo fora do projeto.')
        return p

    def set_workspace(self,path):
        self.workspace = Path(path).resolve()
        self.tree.setRootIndex(self.file_model.setRootPath(str(self.workspace)))
        self.project_label.setText(self.workspace.name.upper())
        self.setWindowTitle(f'MyIDE 0.5 — {self.workspace.name}')
        self.histories.clear(); self.ai_chat.clear(); self.update_status()

    def open_workspace(self):
        if self.is_busy(): return
        path = QFileDialog.getExistingDirectory(self,'Open Folder',str(self.workspace))
        if not path or not self.confirm_unsaved(): return
        while self.tabs.count():
            e = self.tabs.widget(0); self.tabs.removeTab(0); e.deleteLater()
        self.set_workspace(path)

    def open_from_tree(self,index):
        p = Path(self.file_model.filePath(index))
        if p.is_file(): self.open_file(p)

    def open_file_dialog(self):
        p,_ = QFileDialog.getOpenFileName(self,'Open File',str(self.workspace))
        if p: self.open_file(p)

    def open_file(self,path):
        if self.is_busy(): return
        try:
            p = self.project_path(path)
            for i in range(self.tabs.count()):
                if self.tabs.widget(i).path == p: self.tabs.setCurrentIndex(i); return
            if p.stat().st_size > 2_000_000: raise ValueError('Arquivo grande demais.')
            text = p.read_text(encoding='utf-8')
            if '\0' in text: raise ValueError('Arquivo binário não suportado.')
            e = CodeEditor(); e.path=p; e.disk_text=text; e.setPlainText(text); e.document().setModified(False)
            i=self.tabs.addTab(e,p.name); self.tabs.setTabToolTip(i,str(p))
            e.document().modificationChanged.connect(lambda _,e=e:self.update_tab(e)); e.cursorPositionChanged.connect(self.update_status)
            self.tabs.setCurrentIndex(i); e.setFocus(); self.update_status()
        except Exception as exc: self.show_error(exc)

    def new_file(self):
        p,_ = QFileDialog.getSaveFileName(self,'New File',str(self.workspace/'untitled.py'),'All files (*)')
        if p:
            try:
                p=self.project_path(p)
                with p.open('x',encoding='utf-8'): pass
                self.open_file(p)
            except Exception as exc: self.show_error(exc)

    def update_tab(self,e):
        i=self.tabs.indexOf(e)
        if i>=0: self.tabs.setTabText(i,e.path.name+(' *' if e.document().isModified() else ''))

    def save_editor(self,e):
        if not e or not e.document().isModified(): return True
        try:
            p=self.project_path(e.path)
            if p.read_text(encoding='utf-8') != e.disk_text: raise RuntimeError('Arquivo alterado externamente. Preserve suas edições antes de recarregar.')
            text=e.toPlainText(); p.write_text(text,encoding='utf-8'); e.disk_text=text; e.document().setModified(False)
            self.statusBar().showMessage(f'Saved: {p.name}',3000); return True
        except Exception as exc: self.show_error(exc); return False

    def save_current(self): return self.save_editor(self.tabs.currentWidget())
    def save_all(self): return all(self.save_editor(self.tabs.widget(i)) for i in range(self.tabs.count()))

    def confirm_unsaved(self):
        if not any(self.tabs.widget(i).document().isModified() for i in range(self.tabs.count())): return True
        b=QMessageBox.StandardButton
        a=QMessageBox.question(self,'Unsaved files','Salvar todos os arquivos?',b.Yes|b.No|b.Cancel,b.Cancel)
        return False if a==b.Cancel else self.save_all() if a==b.Yes else True

    def close_tab(self,i):
        if self.is_busy(): return
        e=self.tabs.widget(i)
        if e.document().isModified():
            b=QMessageBox.StandardButton; a=QMessageBox.question(self,'Save',f'Salvar {e.path.name}?',b.Yes|b.No|b.Cancel,b.Cancel)
            if a==b.Cancel or (a==b.Yes and not self.save_editor(e)): return
        self.tabs.removeTab(i); e.deleteLater()

    def refresh_files(self):
        for i in reversed(range(self.tabs.count())):
            e=self.tabs.widget(i)
            if e.document().isModified(): continue
            try:
                p=self.project_path(e.path)
                if not p.exists(): self.tabs.removeTab(i); e.deleteLater(); continue
                if p.stat().st_size > 2_000_000: continue
                text=p.read_text(encoding='utf-8')
                if text!=e.disk_text: e.setPlainText(text); e.disk_text=text; e.document().setModified(False)
            except Exception as exc: self.ai_chat.appendPlainText(f'[IDE] {exc}')

    def setup_process(self):
        self.process=QProcess(self); self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.decoder=codecs.getincrementaldecoder('utf-8')(errors='replace')
        self.process.readyReadStandardOutput.connect(self.read_output); self.process.finished.connect(self.program_finished); self.process.errorOccurred.connect(self.process_error); self.process.stateChanged.connect(self.update_controls)

    def run_program(self):
        if self.is_busy(): return
        e=self.tabs.currentWidget()
        if not e or e.path.suffix.lower()!='.py': return self.show_error('Abra um arquivo Python.')
        if not self.save_all(): return
        try: p=self.project_path(e.path)
        except Exception as exc: return self.show_error(exc)
        self.output.clear(); self.decoder.reset(); self.output.appendPlainText(f'> python {p.name}\n'); self.process.setWorkingDirectory(str(self.workspace)); self.process.start(python_executable(),['-X','utf8','-u',str(p)]); self.update_controls()

    def append_output(self,text):
        self.output.moveCursor(QTextCursor.MoveOperation.End); self.output.insertPlainText(text); self.output.ensureCursorVisible()
    def read_output(self): self.append_output(self.decoder.decode(bytes(self.process.readAllStandardOutput())))
    def send_console_input(self):
        if self.process.state()!=QProcess.ProcessState.Running: return
        value=self.console_input.text(); self.append_output(value+'\n'); self.process.write((value+'\n').encode('utf-8')); self.console_input.clear()
    def stop_program(self):
        if self.process.state()!=QProcess.ProcessState.NotRunning: self.process.kill()
    def program_finished(self,exit_code,exit_status):
        self.read_output(); self.append_output(self.decoder.decode(b'',final=True)); self.append_output(f'\n[Exit: {exit_code}]\n'); self.refresh_files(); self.update_controls()
    def process_error(self,error): self.append_output(f'\nErro: {self.process.errorString()}\n'); self.update_controls()

    def change_provider(self,provider): self.model.setText('llama3.1:8b' if provider=='Ollama' else 'myide-coder')
    def clear_chat(self):
        if not self.is_busy(): self.histories.clear(); self.ai_chat.clear()
    def send_ai(self):
        if self.is_busy(): return
        prompt=self.prompt.toPlainText().strip(); model=self.model.text().strip()
        if not prompt: return
        if not model: return self.show_error('Informe o modelo.')
        mode=self.mode.currentText(); provider=self.provider.currentText(); e=self.tabs.currentWidget()
        if mode=='Agent' and any(self.tabs.widget(i).document().isModified() for i in range(self.tabs.count())):
            b=QMessageBox.StandardButton
            if QMessageBox.question(self,'Save','Salvar os arquivos antes de iniciar o agente?',b.Yes|b.Cancel,b.Cancel)!=b.Yes or not self.save_all(): return
        code=e.toPlainText() if e else ''
        if e and mode=='Agent': prompt += f'\n\nActive file: {e.path.relative_to(self.workspace)}'
        self.ai_chat.appendPlainText(f'\nVocê:\n{prompt}\n'); self.prompt.clear()
        self.history_key=(str(self.workspace),provider,model,mode)
        self.worker=AIWorker(str(self.workspace),provider,model,mode,prompt,code,self.histories.get(self.history_key,[]).copy())
        self.worker.message.connect(self.ai_chat.appendPlainText); self.worker.approval_requested.connect(self.approve_operation); self.worker.result.connect(self.receive_ai); self.worker.finished.connect(self.ai_finished); self.worker.start(); self.update_controls()

    def approve_operation(self,message):
        if self.worker and self.worker.isInterruptionRequested():
            self.worker.respond_to_approval(False)
            return
        dialog=QDialog(self); dialog.setWindowTitle('MyIDE — Autorizar operação'); dialog.resize(780,520); layout=QVBoxLayout(dialog); layout.addWidget(QLabel('Revise a operação antes de autorizar:'))
        preview=QPlainTextEdit(); preview.setReadOnly(True); preview.setPlainText(message); layout.addWidget(preview)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Yes|QDialogButtonBox.StandardButton.No); buttons.accepted.connect(dialog.accept); buttons.rejected.connect(dialog.reject); buttons.button(QDialogButtonBox.StandardButton.No).setDefault(True); layout.addWidget(buttons)
        allowed=dialog.exec()==QDialog.DialogCode.Accepted
        if self.worker: self.worker.respond_to_approval(allowed)
    def receive_ai(self,answer,history): self.histories[self.history_key]=history; self.ai_chat.appendPlainText(f'\nMyIDE AI:\n{answer}\n')
    def ai_finished(self):
        worker=self.worker; self.worker=None
        if worker:
            if worker.mode=='Agent': self.refresh_files()
            worker.deleteLater()
        self.update_controls()
    def is_busy(self): return self.worker is not None or self.process.state()!=QProcess.ProcessState.NotRunning
    def update_controls(self,*_):
        busy=self.is_busy(); running=self.process.state()!=QProcess.ProcessState.NotRunning
        for action in self.actions: action.setEnabled(not busy)
        for widget in [self.tree,self.new_button,self.folder_button,self.provider,self.model,self.mode,self.prompt,self.send_button,self.clear_chat_button]: widget.setEnabled(not busy)
        self.tabs.setTabsClosable(not busy)
        for i in range(self.tabs.count()): self.tabs.widget(i).setReadOnly(busy)
        self.console_input.setEnabled(running); self.stop_button.setEnabled(running); self.send_button.setText('Processando...' if self.worker else 'Send'); self.update_status()
    def update_status(self,*_):
        e=self.tabs.currentWidget(); status='MyIDE | Local AI'
        if self.worker: status+=' | IA processando'
        if e:
            c=e.textCursor(); status+=f' | {e.path.name} | Ln {c.blockNumber()+1}, Col {c.positionInBlock()+1} | UTF-8'
        self.statusBar().showMessage(status)
    def show_error(self,error): QMessageBox.warning(self,'MyIDE',str(error))
    def closeEvent(self,event):
        if self.is_busy(): self.show_error('Existe uma operação em andamento.'); event.ignore(); return
        if self.confirm_unsaved(): event.accept()
        else: event.ignore()
    def setup_theme(self):
        self.setStyleSheet('''QWidget {background:#202124;color:#d4d4d4;font-size:13px;} QPlainTextEdit {background:#181818;color:#d4d4d4;border:1px solid #333;selection-background-color:#264f78;} QTreeView {border:none;} QTreeView::item {padding:4px;} QTreeView::item:selected {background:#37373d;} QLineEdit,QComboBox {background:#303030;border:1px solid #414141;padding:6px;border-radius:4px;} QPushButton {background:#315c8d;color:white;border:0;border-radius:3px;padding:7px;} QPushButton:hover {background:#4174aa;} QPushButton:disabled {background:#333;color:#888;} QTabWidget::pane {border:0;} QTabBar::tab {background:#292929;padding:8px 14px;} QTabBar::tab:selected {background:#181818;border-top:2px solid #5795ef;} QMenuBar::item:selected,QMenu::item:selected {background:#315c8d;} QToolBar {border:0;spacing:8px;} QSplitter::handle {background:#333;}''')

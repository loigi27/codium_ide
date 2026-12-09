"""MyIDE 0.8 desktop interface."""
import os
import sys
import ast
import shutil
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QSize, QFileInfo, QSettings, QByteArray, QRectF, QProcess
from PySide6.QtGui import QAction, QActionGroup, QTextCursor, QKeySequence, QIcon, QFont, QPixmap, QPainter
from PySide6.QtWidgets import (QApplication, QWidget, QHBoxLayout, QVBoxLayout, QToolButton, QStyle, QDockWidget, QDialog, QLineEdit, QPushButton, QLabel, QMenu, QInputDialog, QMessageBox, QFileDialog, QListWidget, QListWidgetItem, QTabWidget, QSplitter, QPlainTextEdit, QStackedWidget, QSizePolicy, QFileIconProvider, QToolBar)
from ide_base import MyIDE, BASE_DIR
from llama_server_manager import LlamaServerManager, ALIAS
from terminal_panel import TerminalPanel
from visual_theme import apply_theme, icon, FileIcons
from extension_store import ExtensionStore
from native_save_typing import SaveTyping
from extension_panel import ExtensionsPanel, insert_snippet


class SearchDialog(QDialog):
    def __init__(self, editor, parent=None):
        super().__init__(parent)
        self.editor = editor
        self.setWindowTitle('Find & Replace')
        self.resize(450, 125)
        self.find = QLineEdit(editor.textCursor().selectedText().replace('\u2029', ''))
        self.replace = QLineEdit()
        self.find.setPlaceholderText('Find text')
        self.replace.setPlaceholderText('Replace with')
        self.status = QLabel('Pesquisa literal, com distinção de maiúsculas.')
        layout = QVBoxLayout(self)
        layout.addWidget(self.find); layout.addWidget(self.replace)
        buttons = QHBoxLayout()
        for name, action in [('Find next', self.next), ('Replace', self.one), ('Replace all', self.all)]:
            b = QPushButton(name); b.clicked.connect(action); buttons.addWidget(b)
        layout.addLayout(buttons); layout.addWidget(self.status)
        self.find.returnPressed.connect(self.next)

    def next(self):
        q = self.find.text()
        if not q: return False
        from PySide6.QtGui import QTextDocument
        flags = QTextDocument.FindFlag.FindCaseSensitively
        if self.editor.find(q, flags): return True
        old = self.editor.textCursor()
        self.editor.moveCursor(QTextCursor.MoveOperation.Start)
        if self.editor.find(q, flags): return True
        self.editor.setTextCursor(old); self.status.setText('Nenhum resultado.'); return False

    def one(self):
        if self.editor.isReadOnly(): return
        q = self.find.text()
        if not q: return
        c = self.editor.textCursor()
        if c.selectedText() != q and not self.next(): return
        self.editor.insertPlainText(self.replace.text()); self.next()

    def all(self):
        if self.editor.isReadOnly(): return
        q = self.find.text()
        if not q: return
        text = self.editor.toPlainText(); count = text.count(q)
        if count:
            c = self.editor.textCursor(); c.beginEditBlock(); c.select(QTextCursor.SelectionType.Document); c.insertText(text.replace(q, self.replace.text())); c.endEditBlock(); self.editor.setTextCursor(c)
        self.status.setText(f'{count} ocorrência(s) substituída(s).')


class MyIDEPro(MyIDE):
    def __init__(self):
        super().__init__()
        self._pending_send = False
        self._close_after_ai = False
        self.llama = LlamaServerManager(BASE_DIR, self)
        self.llama.changed.connect(self.update_server_controls)
        self.llama.ready.connect(self.server_ready)
        self.llama.failed.connect(self.server_failed)
        self.provider.currentTextChanged.connect(self.update_server_controls)
        QApplication.instance().aboutToQuit.connect(lambda: self.llama.stop(wait=True))
        self.update_server_controls()

    def is_busy(self):
        return super().is_busy() or getattr(self, '_pending_send', False)

    def send_ai(self):
        if self.is_busy() or not self.prompt.toPlainText().strip():
            return
        if self.provider.currentText() != 'MyOllama':
            return super().send_ai()
        if not self.model.text().strip():
            return self.show_error('Informe o modelo.')
        if self.llama.state == 'stopping' or (self.llama.state == 'error' and self.llama.owned):
            return self.show_error('O servidor ainda está encerrando. Tente novamente quando estiver parado.')
        self._pending_send = True
        self.update_controls()
        self.llama.ensure_ready()

    def server_ready(self):
        if not self._pending_send:
            return
        self._pending_send = False
        self.update_controls()
        # An existing external server is left untouched. Our server uses this alias.
        if self.llama.owned:
            self.model.setText(ALIAS)
        super().send_ai()

    def server_failed(self, message):
        self._pending_send = False
        self.ai_chat.appendPlainText('[llama-server] ' + message)
        self.update_controls()

    def start_server(self):
        if self.provider.currentText() == 'MyOllama' and not self.worker:
            self.llama.ensure_ready()

    def kill_server(self):
        if not self.llama.owned and not self.llama.checking:
            return
        self._pending_send = False
        worker = self.worker
        if worker and worker.provider == 'MyOllama' and self.llama.owned:
            worker.requestInterruption()
            worker.respond_to_approval(False)
        self.llama.stop()
        self.ai_chat.appendPlainText('[llama-server] Encerramento solicitado. A próxima mensagem poderá iniciar o servidor novamente.')
        self.update_controls()

    def update_server_controls(self, *_):
        if not hasattr(self, 'llama'):
            return
        state = self.llama.state
        labels = {'stopped': 'Offline', 'checking': 'Verificando…',
                  'starting': 'Carregando modelo…', 'running': 'Online · MyIDE',
                  'external': 'Online · externo', 'stopping': 'Encerrando…', 'error': 'Erro — veja o chat'}
        local = self.provider.currentText() == 'MyOllama'
        self.server_label.setText('llama-server: ' + labels[state])
        self.server_label.setToolTip(str(self.llama.log_path))
        can_start = local and not self.worker and state in ('stopped', 'error', 'external') and not self.llama.owned
        can_kill = (self.llama.owned and state != 'stopping') or self.llama.checking
        self.server_start.setEnabled(can_start)
        self.server_kill.setEnabled(can_kill)
        if hasattr(self, 'server_start_action'):
            self.server_start_action.setEnabled(can_start)
            self.server_kill_action.setEnabled(can_kill)
        if self._pending_send:
            self.send_button.setText('Carregando modelo…')

    def ai_finished(self):
        super().ai_finished()
        if self._close_after_ai:
            self._close_after_ai = False
            QTimer.singleShot(0, self.close)

    def setup_interface(self):
        super().setup_interface()
        original = self.takeCentralWidget()
        self.horizontal_split = original
        self.explorer_panel = original.widget(0)
        self.center_panel = original.widget(1)
        self.ai_panel = original.widget(2)
        # A persistent bottom panel spanning the working area.
        old_console = self.center_panel.widget(1)
        old_console.setParent(None)
        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.setDocumentMode(True)
        self.terminal = TerminalPanel(lambda: self.workspace)
        self.bottom_tabs.addTab(self.terminal, 'TERMINAL')
        self.bottom_tabs.addTab(old_console, 'OUTPUT')
        self.problems = QPlainTextEdit(); self.problems.setReadOnly(True)
        self.problems.setPlaceholderText('Use Check Python Syntax para verificar o arquivo.')
        self.bottom_tabs.addTab(self.problems, 'PROBLEMS')
        self.bottom_tabs.setCurrentWidget(self.terminal)
        bottom = QWidget(); bottom.setObjectName('bottomPanel')
        bottom_layout = QVBoxLayout(bottom); bottom_layout.setContentsMargins(0,0,0,0); bottom_layout.setSpacing(0)
        hide = QToolButton(); hide.setIcon(icon('close')); hide.setIconSize(QSize(15,15)); hide.setToolTip('Ocultar painel (Ctrl+J)'); hide.clicked.connect(self.toggle_bottom)
        self.bottom_tabs.setCornerWidget(hide, Qt.Corner.TopRightCorner); bottom_layout.addWidget(self.bottom_tabs)
        self.bottom_panel = bottom
        self.vertical_split = QSplitter(Qt.Orientation.Vertical)
        self.vertical_split.addWidget(original); self.vertical_split.addWidget(bottom)
        self.vertical_split.setChildrenCollapsible(False)
        self.vertical_split.setStretchFactor(0, 3); self.vertical_split.setStretchFactor(1, 1)
        original.setChildrenCollapsible(False)
        original.setStretchFactor(0,0); original.setStretchFactor(1,1); original.setStretchFactor(2,0)
        self.explorer_panel.setMinimumWidth(155); self.ai_panel.setMinimumWidth(245)
        self.center_panel.setMinimumWidth(160)
        self.bottom_panel.setMinimumHeight(135)
        # Search is a real view in the same left sidebar, not a floating dock.
        self.search_results = QListWidget(); self.search_results.itemActivated.connect(self.open_result)
        self.search_input = QLineEdit(); self.search_input.setPlaceholderText('Pesquisar texto no projeto')
        self.search_input.returnPressed.connect(self.search_project)
        search = QWidget(); ll = QVBoxLayout(search); ll.addWidget(QLabel('SEARCH')); ll.addWidget(self.search_input)
        go = QPushButton('Search'); go.clicked.connect(self.search_project); ll.addWidget(go); ll.addWidget(self.search_results)
        sidebar = QStackedWidget(); sidebar.setObjectName('sidebar'); sidebar.setMinimumWidth(145)
        previous = original.replaceWidget(0, sidebar)
        sidebar.addWidget(previous); sidebar.addWidget(search)
        self.sidebar = sidebar; self.search_panel = search
        self.panel_sizes = {"left": 220, "right": 320, "bottom": 240}
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self.explorer_menu)
        folder = QPushButton('New Folder'); folder.clicked.connect(self.new_folder)
        self.explorer_panel.layout().insertWidget(2, folder); self.new_folder_button = folder
        self.new_button.setText('New File')
        # Activity bar remains visible even when the other panels are hidden.
        root = QWidget(); layout = QHBoxLayout(root)
        layout.setSpacing(0); layout.setContentsMargins(0,0,0,0)
        activity = QWidget(); activity.setObjectName('activityBar'); activity.setFixedWidth(42)
        bar = QVBoxLayout(activity); bar.setContentsMargins(0,4,0,4); bar.setSpacing(2)
        specs = [('Files', 'files', self.toggle_explorer),
                 ('Search', 'search', self.show_search),
                 ('Run Python', 'run', self.run_program),
                 ('Terminal', 'shell', self.toggle_bottom),
                 ('AI Assistant', 'ai', self.toggle_ai),
                 ('Extensions', 'extensions', self.show_extensions)]
        self.activity_buttons = {}
        for name, glyph, callback in specs:
            button = QToolButton(); button.setObjectName('activityButton'); button.setIcon(icon(glyph))
            button.setIconSize(QSize(20,20)); button.setToolTip(name); button.setFixedSize(42,40)
            if name in ('Files','Search','Terminal','AI Assistant'):
                button.setCheckable(True)
            button.clicked.connect(callback); bar.addWidget(button); self.activity_buttons[name] = button
        bar.addStretch()
        reset = QToolButton(); reset.setObjectName('activityButton'); reset.setIcon(icon('layout')); reset.setIconSize(QSize(21,21)); reset.setFixedSize(42,40); reset.setToolTip('Restaurar layout'); reset.clicked.connect(self.reset_layout); bar.addWidget(reset)
        layout.addWidget(activity); layout.addWidget(self.vertical_split,1); self.setCentralWidget(root)
        self.polish_panels()
        self.sidebar.currentChanged.connect(self.sync_activity)
        self.sync_activity()
        self._layout_initialized = False

    def showEvent(self, event):
        super().showEvent(event)
        if not getattr(self, "_layout_initialized", False):
            self._layout_initialized = True
            QTimer.singleShot(0, self.reset_layout)
            QTimer.singleShot(150, self.ensure_terminal)

    def reset_layout(self):
        self.sidebar.show(); self.sidebar.setCurrentWidget(self.explorer_panel)
        self.ai_panel.show(); self.bottom_panel.show(); self.bottom_tabs.show()
        self.bottom_tabs.setCurrentWidget(self.terminal)
        width = max(600, self.horizontal_split.width())
        left = min(235, max(175, width // 5)); right = min(350, max(245, width // 4))
        self.horizontal_split.setSizes([left, max(160, width-left-right), right])
        self.panel_sizes.update(left=left, right=right)
        height = max(400, self.vertical_split.height())
        bottom = min(275, max(175, height // 3))
        self.vertical_split.setSizes([height-bottom, bottom])
        self.panel_sizes["bottom"] = bottom
        self.sync_activity()
        self.ensure_terminal()

    def ensure_terminal(self):
        if self.isVisible() and self.terminal.view.proc is None:
            self.terminal.start(focus=False)

    def setup_menu(self):
        super().setup_menu()
        view = self.menuBar().addMenu('View')
        edit = next(a.menu() for a in self.menuBar().actions() if a.text() == 'Edit')
        self.add_action(edit, 'Find & Replace', 'Ctrl+H', self.find_replace)
        self.add_action(edit, 'Find', 'Ctrl+F', self.find_replace)
        self.add_action(edit, 'Go to Line', 'Ctrl+G', self.goto_line)
        # Do not put layout commands in self.actions: the base class disables
        # editing actions while the agent or a Python process is active.
        self.panel_actions = {}
        for key, label, shortcut, callback in [
            ('left', 'Explorer', 'Ctrl+B', self.toggle_sidebar),
            ('bottom', 'Terminal', 'Ctrl+J', self.toggle_bottom),
            ('right', 'AI Assistant', 'Ctrl+Shift+A', self.toggle_ai),
        ]:
            action = QAction(label, self)
            action.setCheckable(True)
            action.setIcon(icon({'left':'files','bottom':'shell','right':'ai'}[key]))
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WindowShortcut)
            action.triggered.connect(callback)
            view.addAction(action)
            self.panel_actions[key] = action
        view.addSeparator()
        self.layout_action = QAction('Reset Layout', self)
        self.layout_action.setIcon(icon('layout'))
        self.layout_action.setShortcut(QKeySequence('Ctrl+Alt+L'))
        self.layout_action.triggered.connect(self.reset_layout)
        view.addAction(self.layout_action)
        search_action = QAction('Search Project', self)
        search_action.setShortcut(QKeySequence('Ctrl+Shift+F'))
        search_action.triggered.connect(self.show_search)
        view.addAction(search_action)
        preview = QAction('Preview SVG', self)
        preview.triggered.connect(self.preview_svg)
        view.addAction(preview)
        # Permanent menu-bar controls remain available even with all panels hidden.
        self.menuBar().setNativeMenuBar(False)
        corner = QWidget(self.menuBar())
        row = QHBoxLayout(corner)
        row.setContentsMargins(2, 0, 4, 0)
        row.setSpacing(2)
        for key, text, glyph in [('left','Explorer','files'), ('bottom','Terminal','shell'), ('right','AI','ai')]:
            button = QToolButton(corner)
            button.setDefaultAction(self.panel_actions[key])
            button.setText(text)
            button.setIcon(icon(glyph))
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            button.setObjectName('compactTool')
            button.setIconSize(QSize(14,14))
            row.addWidget(button)
        reset = QToolButton(corner)
        reset.setDefaultAction(self.layout_action)
        reset.setText('Layout')
        reset.setIcon(icon('layout'))
        reset.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        reset.setObjectName('compactTool')
        reset.setIconSize(QSize(14,14))
        row.addWidget(reset)
        self.menuBar().setCornerWidget(corner, Qt.Corner.TopRightCorner)
        self.sync_activity()
        self.extension_store = ExtensionStore()
        self.extensions_panel = ExtensionsPanel(self.extension_store, self.sidebar)
        self.sidebar.addWidget(self.extensions_panel)
        self.extensions_panel.changed.connect(self.refresh_extension_languages)
        self.extensions_panel.close_requested.connect(lambda: self.set_panel_visible('left', False))
        self.activity_buttons['Extensions'].setCheckable(True)
        extensions = self.menuBar().addMenu('Extensions')
        manage = QAction('Manage Extensions', self); manage.setIcon(icon('extensions')); manage.setShortcut(QKeySequence('Ctrl+Shift+X')); manage.triggered.connect(self.show_extensions); extensions.addAction(manage)
        self.add_action(extensions, 'Insert Snippet', 'Ctrl+Alt+I', self.insert_extension_snippet)
        extensions.addSeparator()
        self.save_typing_toggle = QAction('Save Typing: Auto Save', self, checkable=True)
        self.save_typing_delay = QAction('Save Typing: Set Delay…', self)
        extensions.addAction(self.save_typing_toggle); extensions.addAction(self.save_typing_delay)
        self.native_save_typing = SaveTyping(self, self.extension_store)
        self.save_typing_toggle.triggered.connect(self.native_save_typing.toggle)
        self.save_typing_delay.triggered.connect(self.native_save_typing.configure_delay)
        self.extensions_panel.changed.connect(self.native_save_typing.refresh)
        self.add_action(view, 'Check Python Syntax', 'Ctrl+Shift+P', self.check_syntax)
        terminal = self.menuBar().addMenu('Terminal')
        self.add_action(terminal, 'New Terminal', 'Ctrl+Shift+T', self.start_terminal)
        show_terminal = QAction('Show Terminal', self); show_terminal.setShortcut(QKeySequence('Ctrl+`')); show_terminal.triggered.connect(self.show_terminal); terminal.addAction(show_terminal)
        self.add_action(terminal, 'Close Session', None, self.terminal.stop)
        server_menu = self.menuBar().addMenu('AI Server')
        self.server_start_action = QAction('Start Server', self)
        self.server_kill_action = QAction('Kill Server', self)
        self.server_start_action.triggered.connect(self.start_server)
        self.server_kill_action.triggered.connect(self.kill_server)
        server_menu.addAction(self.server_start_action)
        server_menu.addAction(self.server_kill_action)
        settings = self.menuBar().addMenu('Settings')
        self.pairs_action = QAction('Auto Close Brackets / Quotes', self, checkable=True, checked=True)
        self.completion_action = QAction('Python Autocomplete', self, checkable=True, checked=True)
        self.pairs_action.toggled.connect(self.update_editor_settings); self.completion_action.toggled.connect(self.update_editor_settings)
        settings.addAction(self.pairs_action); settings.addAction(self.completion_action)
        settings.addSeparator()
        theme_menu = settings.addMenu('Color Theme')
        self.theme_settings = QSettings('MyIDE', 'Workbench')
        self.color_theme = self.theme_settings.value('appearance/theme', 'matrix', type=str)
        if self.color_theme not in ('matrix', 'dark'):
            self.color_theme = 'matrix'
        self.theme_group = QActionGroup(self)
        self.theme_group.setExclusive(True)
        self.theme_actions = {}
        for key, label in [('matrix', 'Matrix (default)'), ('dark', 'Dark Workbench')]:
            action = QAction(label, self)
            action.setCheckable(True)
            action.setChecked(key == self.color_theme)
            self.theme_group.addAction(action)
            theme_menu.addAction(action)
            action.triggered.connect(lambda checked=False, theme=key: self.select_theme(theme))
            self.theme_actions[key] = action

    def show_extensions(self):
        self.sidebar.setCurrentWidget(self.extensions_panel)
        self.set_panel_visible('left', True)
        if self.panel_sizes['left'] < 310:
            self.panel_sizes['left'] = 340
            self.restore_panel_sizes()
        self.extensions_panel.query.setFocus()

    def refresh_extension_languages(self):
        for i in range(self.tabs.count()):
            editor=self.tabs.widget(i)
            editor.apply_extension_language(self.extension_store.language(editor.path))
        self.update_status()

    def insert_extension_snippet(self):
        if not self.is_busy(): insert_snippet(self, self.extension_store)

    def select_theme(self, theme):
        self.color_theme = theme
        self.theme_actions[theme].setChecked(True)
        self.theme_settings.setValue('appearance/theme', theme)
        self.theme_settings.sync()
        apply_theme(self, theme)
        for i in range(self.tabs.count()):
            self.tabs.widget(i).set_theme(theme)
        self.statusBar().showMessage('Theme: ' + ('Matrix' if theme == 'matrix' else 'Dark Workbench'), 3000)

    def polish_panels(self):
        self.explorer_panel.setObjectName('explorerPanel')
        self.ai_panel.setObjectName('assistantPanel')
        self.file_icons = FileIcons()
        self.file_model.setIconProvider(self.file_icons)
        self.tree.setIndentation(15); self.tree.setIconSize(QSize(18,18)); self.tree.setUniformRowHeights(True)
        self.tree.setAnimated(False)
        # Reuse the original controls and signals; only rebuild their layout.
        ex = self.explorer_panel.layout()
        while ex.count():
            item = ex.takeAt(0)
            if item.layout():
                child = item.layout()
                while child.count(): child.takeAt(0)
                child.deleteLater()
        ex.setContentsMargins(6,5,6,4); ex.setSpacing(2)
        row = QHBoxLayout(); row.setSpacing(2)
        title = QLabel('EXPLORER'); title.setObjectName('sectionTitle'); row.addWidget(title); row.addStretch()
        for button, glyph, tip in [(self.new_button,'newfile','New file'),(self.new_folder_button,'newfolder','New folder'),(self.folder_button,'folder','Open folder')]:
            button.setText(''); button.setIcon(icon(glyph)); button.setIconSize(QSize(16,16)); button.setToolTip(tip); button.setObjectName('iconButton'); button.setFixedSize(24,24); row.addWidget(button)
        close_left = QToolButton(); close_left.setObjectName('compactTool'); close_left.setIcon(icon('close')); close_left.setToolTip('Hide sidebar (Ctrl+B)'); close_left.clicked.connect(lambda: self.set_panel_visible('left', False)); row.addWidget(close_left)
        ex.addLayout(row); self.project_label.setObjectName('workspaceTitle'); ex.addWidget(self.project_label); ex.addWidget(self.tree,1)
        # Compact model controls above chat, with a single composer below.
        ai = self.ai_panel.layout()
        keep = (self.provider,self.model,self.mode,self.clear_chat_button,self.ai_chat,self.prompt,self.send_button)
        while ai.count():
            w = ai.takeAt(0).widget()
            if w is not None and w not in keep: w.deleteLater(); w.hide()
        ai.setContentsMargins(9,5,9,7); ai.setSpacing(5)
        row = QHBoxLayout(); title = QLabel('AI ASSISTANT'); title.setObjectName('sectionTitle'); row.addWidget(title); row.addStretch()
        self.clear_chat_button.setText(''); self.clear_chat_button.setIcon(icon('plus')); self.clear_chat_button.setToolTip('New conversation'); self.clear_chat_button.setObjectName('iconButton'); self.clear_chat_button.setFixedSize(24,24); row.addWidget(self.clear_chat_button)
        close_ai = QToolButton(); close_ai.setObjectName('compactTool'); close_ai.setIcon(icon('close')); close_ai.setToolTip('Hide AI assistant (Ctrl+Shift+A)'); close_ai.clicked.connect(lambda: self.set_panel_visible('right', False)); row.addWidget(close_ai); ai.addLayout(row)
        local = QLabel('Local inference  /  offline mode'); local.setObjectName('localLabel'); ai.addWidget(local)
        options = QHBoxLayout(); options.setSpacing(6); options.addWidget(self.mode,2); options.addWidget(self.provider,3); ai.addLayout(options)
        self.model.setPlaceholderText('Model name'); self.model.setToolTip('Model name'); ai.addWidget(self.model)
        server_row = QHBoxLayout(); server_row.setSpacing(4)
        self.server_start = QPushButton('Start Server'); self.server_start.setToolTip('Iniciar llama-server local'); self.server_start.clicked.connect(self.start_server)
        self.server_kill = QPushButton('Kill Server'); self.server_kill.setToolTip('Encerrar somente o servidor iniciado pela MyIDE'); self.server_kill.clicked.connect(self.kill_server)
        self.server_start.setEnabled(False); self.server_kill.setEnabled(False)
        server_row.addWidget(self.server_start); server_row.addWidget(self.server_kill); ai.addLayout(server_row)
        self.server_label = QLabel('llama-server: Offline'); self.server_label.setObjectName('localLabel'); ai.addWidget(self.server_label)
        self.ai_chat.setObjectName('chatHistory'); self.ai_chat.setPlaceholderText('Your local coding assistant.\n\nAsk about your code or switch to Agent to make changes.'); ai.addWidget(self.ai_chat,1)
        composer = QWidget(); composer.setObjectName('assistantComposer')
        cl = QVBoxLayout(composer); cl.setContentsMargins(5,4,5,4); cl.setSpacing(2)
        self.prompt.setObjectName('composer'); self.prompt.setPlaceholderText('Ask, edit, build…'); self.prompt.setMinimumHeight(64); self.prompt.setMaximumHeight(96); cl.addWidget(self.prompt)
        cr = QHBoxLayout(); cr.setContentsMargins(0,0,0,0); cr.addStretch()
        self.send_button.setObjectName('primaryButton'); self.send_button.setIcon(icon('send')); self.send_button.setToolTip('Enviar mensagem'); cr.addWidget(self.send_button); cl.addLayout(cr); ai.addWidget(composer)
        self.tabs.setObjectName('editorTabs'); self.tabs.setIconSize(QSize(17,17)); self.tabs.tabBar().setExpanding(False); self.bottom_tabs.setObjectName('panelTabs')
        self.problems.setObjectName('panelOutput'); self.output.setObjectName('panelOutput')
        self.search_panel.layout().setContentsMargins(10,8,10,8)
        # Welcome view without creating a fake document tab.
        old = self.center_panel.widget(0)
        self.editor_stack = QStackedWidget(); self.editor_stack.setObjectName('editorStack')
        self.center_panel.replaceWidget(0,self.editor_stack)
        document_panel = QWidget(); dl = QVBoxLayout(document_panel); dl.setContentsMargins(0,0,0,0); dl.setSpacing(0)
        self.breadcrumbs = QLabel(''); self.breadcrumbs.setObjectName('breadcrumbs')
        self.breadcrumbs.setTextFormat(Qt.TextFormat.PlainText)
        dl.addWidget(self.breadcrumbs)
        dl.addWidget(old,1)
        self.editor_stack.addWidget(document_panel)
        welcome = QWidget(); welcome.setObjectName('welcomePanel'); wl = QVBoxLayout(welcome); wl.setContentsMargins(24,18,24,18); wl.addStretch(1)
        mark = QLabel(); mark.setPixmap(icon('logo').pixmap(48,48)); mark.setAlignment(Qt.AlignmentFlag.AlignCenter); wl.addWidget(mark)
        name = QLabel('MyIDE'); name.setObjectName('welcomeTitle'); name.setAlignment(Qt.AlignmentFlag.AlignCenter); wl.addWidget(name)
        sub = QLabel('Your local development environment'); sub.setObjectName('mutedLabel'); sub.setAlignment(Qt.AlignmentFlag.AlignCenter); wl.addWidget(sub); wl.addSpacing(15)
        for label, fn, shortcut, glyph in [('New file',self.new_file,'Ctrl+N','newfile'),('Open file',self.open_file_dialog,'Ctrl+O','file'),('Open project',self.open_workspace,'Ctrl+Shift+O','folder')]:
            btn=QPushButton(f'{label}   ·   {shortcut}'); btn.setIcon(icon(glyph)); btn.setObjectName('welcomeAction'); btn.clicked.connect(fn); wl.addWidget(btn,0,Qt.AlignmentFlag.AlignHCenter)
        wl.addStretch(2); self.editor_stack.addWidget(welcome)
        self.tabs.currentChanged.connect(self.update_welcome); self.update_welcome()
        self.status_language = QLabel(''); self.status_language.setObjectName('statusSegment')
        self.status_position = QLabel(''); self.status_position.setObjectName('statusSegment')
        self.statusBar().addPermanentWidget(self.status_position)
        self.statusBar().addPermanentWidget(self.status_language)

    def update_welcome(self, *_):
        self.editor_stack.setCurrentIndex(0 if self.tabs.count() else 1)
        e = self.tabs.currentWidget()
        if e and e.path:
            try: value = str(e.path.relative_to(self.workspace))
            except ValueError: value = e.path.name
            self.breadcrumbs.setText(self.workspace.name + '  ›  ' + value.replace('\\','  ›  ').replace('/','  ›  '))
        else:
            self.breadcrumbs.clear()

    def setup_theme(self):
        apply_theme(self, self.color_theme)
        self.setWindowIcon(icon('logo'))
        self.save_action.setIcon(icon('save')); self.run_action.setIcon(icon('run'))
        for toolbar in self.findChildren(QToolBar):
            toolbar.hide()
        run = QToolButton(); run.setObjectName("compactTool"); run.setDefaultAction(self.run_action); run.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly); run.setIconSize(QSize(16,16)); self.tabs.setCornerWidget(run, Qt.Corner.TopRightCorner)

    def sync_activity(self, *_):
        if not hasattr(self, 'activity_buttons'):
            return
        visible = not self.sidebar.isHidden()
        self.activity_buttons['Files'].setChecked(visible and self.sidebar.currentWidget() is self.explorer_panel)
        self.activity_buttons['Search'].setChecked(visible and self.sidebar.currentWidget() is self.search_panel)
        self.activity_buttons['Extensions'].setChecked(visible and self.sidebar.currentWidget() is getattr(self,'extensions_panel',None))
        self.activity_buttons['Terminal'].setChecked(not self.bottom_panel.isHidden())
        self.activity_buttons['AI Assistant'].setChecked(not self.ai_panel.isHidden())
        if hasattr(self, 'panel_actions'):
            for key, panel in [('left', self.sidebar), ('right', self.ai_panel), ('bottom', self.bottom_panel)]:
                self.panel_actions[key].setChecked(not panel.isHidden())

    def restore_panel_sizes(self):
        width = max(1, self.horizontal_split.width())
        left = 0 if self.sidebar.isHidden() else min(self.panel_sizes['left'], max(155, width // 3))
        right = 0 if self.ai_panel.isHidden() else min(self.panel_sizes['right'], max(245, width // 2))
        self.horizontal_split.setSizes([left, max(160, width-left-right), right])
        height = max(1, self.vertical_split.height())
        bottom = 0 if self.bottom_panel.isHidden() else min(self.panel_sizes['bottom'], max(135, height // 2))
        self.vertical_split.setSizes([max(160, height-bottom), bottom])

    def set_panel_visible(self, key, visible):
        panel = {'left': self.sidebar, 'right': self.ai_panel, 'bottom': self.bottom_panel}[key]
        # Remember the user's divider positions before changing visibility.
        for name, widget, splitter, position in [
            ('left', self.sidebar, self.horizontal_split, 0),
            ('right', self.ai_panel, self.horizontal_split, 2),
            ('bottom', self.bottom_panel, self.vertical_split, 1),
        ]:
            if not widget.isHidden():
                size = splitter.sizes()[position]
                if size > 0:
                    self.panel_sizes[name] = size
        panel.setVisible(visible)
        self.restore_panel_sizes()
        self.sync_activity()
        if key == 'bottom' and visible:
            self.bottom_tabs.show()
            self.ensure_terminal()

    def toggle_explorer(self):
        if not self.sidebar.isHidden() and self.sidebar.currentWidget() is self.explorer_panel:
            self.set_panel_visible('left', False)
        else:
            self.sidebar.setCurrentWidget(self.explorer_panel)
            self.set_panel_visible('left', True)

    def toggle_sidebar(self):
        self.set_panel_visible('left', self.sidebar.isHidden())

    def toggle_ai(self):
        self.set_panel_visible('right', self.ai_panel.isHidden())

    def toggle_bottom(self):
        self.set_panel_visible('bottom', self.bottom_panel.isHidden())

    def show_terminal(self):
        self.bottom_tabs.setCurrentWidget(self.terminal)
        self.set_panel_visible('bottom', True)
        self.terminal.view.setFocus()

    def start_terminal(self):
        self.bottom_tabs.setCurrentWidget(self.terminal)
        self.set_panel_visible('bottom', True)
        self.terminal.stop(); self.terminal.start()

    def show_search(self):
        self.sidebar.setCurrentWidget(self.search_panel)
        self.set_panel_visible('left', True)
        self.search_input.setFocus()

    def preview_svg(self):
        editor = self.tabs.currentWidget()
        if not editor or not editor.path or editor.path.suffix.lower() != '.svg':
            self.show_error('Abra um arquivo .svg para visualizar.')
            return
        try:
            from PySide6.QtSvg import QSvgRenderer
            renderer = QSvgRenderer(QByteArray(editor.toPlainText().encode('utf-8')))
            if not renderer.isValid():
                raise ValueError('SVG inválido ou não suportado pelo Qt.')
            size = renderer.defaultSize()
            if size.width() <= 0 or size.height() <= 0:
                size = QSize(480, 320)
            size.scale(QSize(680, 460), Qt.AspectRatioMode.KeepAspectRatio)
            pixmap = QPixmap(size)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter, QRectF(0, 0, size.width(), size.height()))
            painter.end()
            dialog = QDialog(self)
            dialog.setWindowTitle('SVG Preview — ' + editor.path.name)
            layout = QVBoxLayout(dialog)
            label = QLabel(dialog)
            label.setPixmap(pixmap)
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            label.setStyleSheet('background: #ffffff; padding: 8px;')
            layout.addWidget(label)
            dialog.exec()
        except Exception as exc:
            self.show_error('Não foi possível visualizar o SVG: ' + str(exc))

    def selected_folder(self):
        index = self.tree.currentIndex()
        if not index.isValid(): return self.workspace
        p = self.project_path(self.file_model.filePath(index))
        return p if p.is_dir() else p.parent

    def new_file(self):
        if self.is_busy(): return
        try:
            base = self.selected_folder()
            name, ok = QInputDialog.getText(self, 'New File', f'Nome do arquivo em {base.name}:')
            if not ok or not name.strip(): return
            if '/' in name or '\\' in name or ':' in name or name in ('.','..'): raise ValueError('Informe apenas o nome do arquivo.')
            p = self.project_path(base / name.strip())
            with p.open('x', encoding='utf-8'): pass
            self.open_file(p)
        except Exception as exc: self.show_error(exc)

    def new_folder(self):
        if self.is_busy(): return
        try:
            base = self.selected_folder()
            name, ok = QInputDialog.getText(self, 'New Folder', 'Nome da pasta:')
            if not ok or not name.strip(): return
            if '/' in name or '\\' in name or ':' in name or name in ('.','..'): raise ValueError('Informe apenas o nome da pasta.')
            self.project_path(base / name.strip()).mkdir()
        except Exception as exc: self.show_error(exc)

    def explorer_menu(self, pos):
        if self.is_busy(): return
        index = self.tree.indexAt(pos)
        if index.isValid(): self.tree.setCurrentIndex(index)
        else: self.tree.clearSelection(); self.tree.setCurrentIndex(self.file_model.index(str(self.workspace)))
        menu = QMenu(self); menu.addAction('New File', self.new_file); menu.addAction('New Folder', self.new_folder)
        if index.isValid():
            path = Path(self.file_model.filePath(index))
            if path.is_file(): menu.addAction('Open', lambda: self.open_file(path))
            menu.addAction('Copy Path', lambda: QApplication.clipboard().setText(str(path)))
        menu.exec(self.tree.viewport().mapToGlobal(pos))

    def update_editor_settings(self, *_):
        for i in range(self.tabs.count()):
            editor = self.tabs.widget(i)
            editor.auto_pairs = self.pairs_action.isChecked(); editor.auto_complete = self.completion_action.isChecked()
            if not editor.auto_complete: editor.completion_timer.stop()

    def open_file(self, path):
        super().open_file(path)
        if hasattr(self, 'pairs_action'): self.update_editor_settings()
        for i in range(self.tabs.count()):
            e = self.tabs.widget(i); e.set_theme(self.color_theme); self.tabs.setTabIcon(i,self.file_icons.icon(QFileInfo(str(e.path))))
            e.apply_extension_language(self.extension_store.language(e.path))
            self.native_save_typing.attach(e)
        self.update_status()

    def set_workspace(self, path):
        if hasattr(self, 'terminal') and self.terminal.view.proc is not None:
            self.terminal.stop()
        super().set_workspace(path)
        self.setWindowTitle(f"MyIDE Pro 0.9.4 — {self.workspace.name}")
        if hasattr(self, 'search_results'): self.search_results.clear()
        if getattr(self, '_layout_initialized', False): QTimer.singleShot(0, self.ensure_terminal)

    def find_replace(self):
        editor = self.tabs.currentWidget()
        if editor and not self.is_busy(): SearchDialog(editor, self).exec()

    def goto_line(self):
        e = self.tabs.currentWidget()
        if not e: return
        line, ok = QInputDialog.getInt(self, 'Go to Line', 'Linha:', e.textCursor().blockNumber()+1, 1, e.blockCount())
        if ok: e.setTextCursor(QTextCursor(e.document().findBlockByNumber(line-1))); e.setFocus()

    def search_project(self):
        if self.is_busy(): return
        query = self.search_input.text().strip()
        self.search_results.clear()
        if not query: return
        count = scanned = 0
        for folder, dirs, names in os.walk(self.workspace):
            dirs[:] = [d for d in dirs if not d.startswith('.') and d not in ('engine','models','node_modules','__pycache__','venv') and not (Path(folder)/d).is_symlink() and not getattr(Path(folder)/d, 'is_junction', lambda:False)()]
            for name in names:
                if name.startswith('.') or name.lower() in ('credentials.json','secrets.json'): continue
                if Path(name).suffix.lower() in ('.key','.pem','.gguf','.exe','.dll'): continue
                scanned += 1
                if scanned > 1000 or count >= 200:
                    self.search_results.addItem('[Limite da pesquisa atingido]'); return
                try:
                    raw = Path(folder)/name
                    if raw.is_symlink(): continue
                    path = self.project_path(raw)
                    if path.stat().st_size > 200000: continue
                    text = path.read_text(encoding='utf-8')
                    if '\0' in text: continue
                except (OSError, UnicodeError, PermissionError): continue
                for n,line in enumerate(text.splitlines(),1):
                    if query.casefold() in line.casefold():
                        item = QListWidgetItem(f'{path.relative_to(self.workspace)}:{n}  {line.strip()[:120]}')
                        item.setData(Qt.ItemDataRole.UserRole, (str(path), n)); self.search_results.addItem(item); count += 1
                        if count >= 200: break
        if not count: self.search_results.addItem('Nenhum resultado.')

    def open_result(self, item):
        if self.is_busy(): return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data: return
        path, n = data; self.open_file(path)
        editor = self.tabs.currentWidget()
        if editor and editor.path == Path(path): editor.setTextCursor(QTextCursor(editor.document().findBlockByNumber(n-1))); editor.setFocus()

    def check_syntax(self):
        e = self.tabs.currentWidget()
        if not e or e.path.suffix.lower() not in ('.py','.pyi','.pyw'): return self.show_error('Abra um arquivo Python.')
        self.bottom_tabs.setCurrentWidget(self.problems); self.set_panel_visible('bottom', True)
        try: ast.parse(e.toPlainText(), filename=str(e.path)); self.problems.setPlainText('Nenhum erro de sintaxe Python encontrado.')
        except SyntaxError as exc: self.problems.setPlainText(f'{e.path.name}:{exc.lineno}:{exc.offset}: {exc.msg}')

    def run_program(self):
        if self.is_busy(): return
        self.bottom_tabs.setCurrentIndex(1); self.set_panel_visible('bottom', True)
        super().run_program()

    def update_controls(self, *_):
        super().update_controls()
        if hasattr(self, 'new_folder_button'): self.new_folder_button.setEnabled(not self.is_busy())
        self.update_server_controls()

    def update_status(self, *_):
        super().update_status()
        e = self.tabs.currentWidget()
        if hasattr(self, 'status_language'):
            self.statusBar().showMessage('Local AI  ·  ' + ('Processing' if self.worker else self.workspace.name))
            self.status_language.setText('UTF-8   ·   ' + e.language if e else '')
            if e:
                c = e.textCursor()
                self.status_position.setText(f'Ln {c.blockNumber()+1}, Col {c.positionInBlock()+1}    Spaces: 4')
            else: self.status_position.clear()

    def closeEvent(self, event):
        if getattr(self,'extensions_panel',None) and self.extensions_panel.future is not None:
            self.show_error('Existe uma operação de extensão em andamento.'); event.ignore(); return
        if self._pending_send:
            self._pending_send = False
            self.update_controls()
        if self.worker and self.worker.provider == 'MyOllama' and self.llama.owned:
            answer = QMessageBox.question(self, 'MyIDE', 'Encerrar o servidor e cancelar a resposta em andamento para fechar a IDE?',
                                         QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                         QMessageBox.StandardButton.No)
            if answer == QMessageBox.StandardButton.Yes:
                self._close_after_ai = True
                self.kill_server()
            event.ignore()
            return
        super().closeEvent(event)
        if event.isAccepted():
            if not self.llama.stop(wait=True):
                self.show_error('O servidor ainda está encerrando. Feche novamente quando estiver parado.')
                event.ignore()
                return
            self.terminal.stop()
            self.extensions_panel.shutdown()


if __name__ == '__main__':
    app = QApplication(sys.argv)
    app.setStyle('Fusion')
    app.setApplicationName('MyIDE')
    app.setFont(QFont('Segoe UI', 9))
    window = MyIDEPro()
    window.show()
    sys.exit(app.exec())

"""Qt adapter for the verified Save Typing VSIX, no external process required."""
from PySide6.QtCore import QObject, QSettings, QTimer
from PySide6.QtWidgets import QApplication, QInputDialog
from native_extensions import clamp_delay

class SaveTyping(QObject):
    def __init__(self, window, store):
        super().__init__(window)
        self.window, self.store = window, store
        self.settings = QSettings('MyIDE', 'NativeExtensions')
        self.active = False
        self.timers = {}
        self.refresh()

    def refresh(self):
        self.active = any(e.get('adapter') == 'save-typing' and e['enabled'] for e in self.store.entries())
        for timer in self.timers.values():
            timer.stop()
        for i in range(self.window.tabs.count()):
            self.attach(self.window.tabs.widget(i))
        self.window.save_typing_toggle.setEnabled(self.active)
        self.window.save_typing_delay.setEnabled(self.active)
        self.window.save_typing_toggle.setChecked(self.enabled())

    def enabled(self):
        return self.active and self.settings.value('saveTyping/enabled', True, type=bool)

    def attach(self, editor):
        if editor in self.timers:
            return
        timer = QTimer(editor)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda e=editor: self.save(e))
        self.timers[editor] = timer
        editor.textChanged.connect(lambda e=editor: self.schedule(e))
        editor.document().modificationChanged.connect(lambda dirty, t=timer, e=editor: self.schedule(e) if dirty else t.stop())
        editor.destroyed.connect(lambda *_, e=editor: self.timers.pop(e, None))

    def schedule(self, editor):
        timer = self.timers.get(editor)
        if timer is None:
            return
        timer.stop()
        if self.enabled() and editor.document().isModified() and not editor.isReadOnly():
            timer.start(clamp_delay(self.settings.value('saveTyping/delay', 1000)))

    def save(self, editor):
        if not self.enabled() or self.window.tabs.indexOf(editor) < 0 or not editor.document().isModified():
            return
        if self.window.is_busy() or editor.isReadOnly() or QApplication.activeModalWidget() is not None:
            self.timers[editor].start(500)
            return
        # Preserve the base editor's external-change guard; do not overwrite a changed file.
        try:
            path = self.window.project_path(editor.path)
            if path.read_text(encoding='utf-8') != editor.disk_text:
                raise RuntimeError('arquivo alterado externamente')
        except Exception as exc:
            self.window.statusBar().showMessage('Save Typing: não salvo (' + str(exc) + ')', 8000)
            return
        if self.window.save_editor(editor):
            self.window.statusBar().showMessage('Save Typing: ' + editor.path.name + ' salvo', 4000)

    def toggle(self, checked):
        self.settings.setValue('saveTyping/enabled', bool(checked))
        self.settings.sync()
        self.refresh()
        self.window.statusBar().showMessage('Save Typing: ' + ('ativado' if self.enabled() else 'desativado'), 4000)

    def configure_delay(self):
        delay, ok = QInputDialog.getInt(self.window, 'Save Typing', 'Pausa antes de salvar (ms):', clamp_delay(self.settings.value('saveTyping/delay', 1000)), 100, 60000, 100)
        if ok:
            self.settings.setValue('saveTyping/delay', delay)
            self.settings.sync()
            self.refresh()

"""Extension manager GUI. All network and archive operations run off the UI thread."""
from concurrent.futures import ThreadPoolExecutor
from PySide6.QtCore import Qt, QTimer, Signal, QSettings
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QListWidget,QListWidgetItem,QTabWidget,QWidget,QFileDialog,QMessageBox,QInputDialog)
from extension_store import ExtensionStore
from pathlib import Path


class ExtensionsPanel(QWidget):
    changed = Signal()
    close_requested = Signal()
    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.store=store; self.future=None; self.callback=None
        self.pool=ThreadPoolExecutor(max_workers=1)
        self.setMinimumWidth(245)
        layout=QVBoxLayout(self)
        title=QLabel('EXTENSIONS  /  Open VSX'); title.setObjectName('sectionTitle'); layout.addWidget(title)
        info=QLabel('Open VSX · VSIX · perfil independente. Snippets, linguagens e adaptadores nativos; JavaScript genérico não suportado.'); info.setWordWrap(True); layout.addWidget(info)
        self.tabs=QTabWidget(); layout.addWidget(self.tabs,1)
        market=QWidget(); ml=QVBoxLayout(market); row=QHBoxLayout()
        self.query=QLineEdit(); self.query.setPlaceholderText('Pesquisar no Open VSX…'); row.addWidget(self.query,1)
        search=QPushButton('Pesquisar'); search.clicked.connect(self.search); row.addWidget(search); ml.addLayout(row)
        self.results=QListWidget(); ml.addWidget(self.results,1)
        install=QPushButton('Baixar selecionada'); install.clicked.connect(self.download); ml.addWidget(install)
        self.tabs.addTab(market,'Catálogo')
        local=QWidget(); ll=QVBoxLayout(local); self.installed=QListWidget(); ll.addWidget(self.installed,1)
        row=QHBoxLayout()
        for name,fn in [('Ativar',lambda:self.enable(True)),('Desativar',lambda:self.enable(False)),('Remover',self.remove)]:
            b=QPushButton(name); b.clicked.connect(fn); row.addWidget(b)
        ll.addLayout(row); self.tabs.addTab(local,'Instaladas')
        row=QHBoxLayout(); imp=QPushButton('Importar VSIX…'); imp.clicked.connect(self.import_vsix); row.addWidget(imp); row.addStretch(); close=QPushButton('Fechar'); close.clicked.connect(self.close_requested.emit); row.addWidget(close); layout.addLayout(row)
        self.status=QLabel(str(store.root)); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.query.returnPressed.connect(self.search)
        self.timer=QTimer(self); self.timer.setInterval(100); self.timer.timeout.connect(self.poll)
        self.refresh()

    def start(self, fn, callback, status):
        if self.future is not None: return
        self.status.setText(status); self.tabs.setEnabled(False)
        self.callback=callback; self.future=self.pool.submit(fn); self.timer.start()

    def poll(self):
        if not self.future or not self.future.done(): return
        future=self.future; self.future=None; self.timer.stop(); self.tabs.setEnabled(True)
        try: self.callback(future.result())
        except Exception as e: self.status.setText(f'Erro: {e}')

    def search(self):
        query=self.query.text().strip()
        if query: self.start(lambda:self.store.search(query),self.show_results,'Pesquisando…')

    def show_results(self, items):
        self.results.clear()
        for x in items:
            ident=f"{x.get('namespace','?')}.{x.get('name','?')}"
            item=QListWidgetItem(f"{x.get('displayName') or ident}   ·   {x.get('version','?')}\n{ident} — {str(x.get('description') or '')[:150]}")
            item.setData(Qt.ItemDataRole.UserRole,x); self.results.addItem(item)
        self.status.setText(f'{len(items)} resultado(s).')

    def download(self):
        item=self.results.currentItem()
        if not item or self.future: return
        data=item.data(Qt.ItemDataRole.UserRole)
        if QMessageBox.question(self,'Baixar extensão',f"Baixar {data.get('namespace')}.{data.get('name')}? O pacote ficará inativo até habilitar recursos nativos.") != QMessageBox.StandardButton.Yes: return
        self.start(lambda:self.store.download(data),self.done_install,'Baixando e verificando manifesto…')

    def import_vsix(self):
        if self.future: return
        path,_=QFileDialog.getOpenFileName(self,'Importar extensão autorizada','','VSIX (*.vsix)')
        if path: self.start(lambda:self.store.install(path),self.done_install,'Importando pacote local…')

    def done_install(self, info):
        self.refresh(); self.tabs.setCurrentIndex(1)
        for i in range(self.installed.count()):
            item = self.installed.item(i); data = item.data(Qt.ItemDataRole.UserRole)
            if (data['id'], data['version']) == (info['id'], info['version']):
                self.installed.setCurrentItem(item); break
        self.changed.emit()
        self.status.setText(f"Instalada: {info['id']} {info['version']}. Licença: {info['license']}. Selecione Ativar para habilitar recursos suportados.")

    def refresh(self):
        self.installed.clear()
        for x in self.store.entries():
            native=x['snippets'] or x.get('languages') or x.get('adapter'); state='Recursos nativos ativos' if x['enabled'] else ('Recursos nativos disponíveis' if native else 'Sem adaptador nativo')
            if x.get('adapter'): state+=' · Adaptador Python'
            elif x['runtime']: state+=' · JS não suportado'
            item=QListWidgetItem(f"{x['name']}  ·  {x['version']}\n{x['id']} — {state}")
            data=dict(x); data['path']=str(data['path']); item.setData(Qt.ItemDataRole.UserRole,data); self.installed.addItem(item)

    def selected(self):
        item=self.installed.currentItem(); return item.data(Qt.ItemDataRole.UserRole) if item else None

    def enable(self, enabled):
        x=self.selected()
        if not x or self.future: return
        try: self.store.enable(x,enabled); self.refresh(); self.changed.emit(); self.status.setText('Preferência atualizada.')
        except Exception as e: self.status.setText(str(e))

    def remove(self):
        x=self.selected()
        if not x or self.future: return
        if QMessageBox.question(self,'Remover',f"Remover {x['id']} {x['version']} apenas da MyIDE?") != QMessageBox.StandardButton.Yes: return
        try: self.store.remove(x); self.refresh(); self.changed.emit(); self.status.setText('Removida.')
        except Exception as e: self.status.setText(str(e))

    def shutdown(self):
        self.pool.shutdown(wait=False, cancel_futures=True)


def insert_snippet(window, store):
    editor=window.tabs.currentWidget()
    if not editor or editor.isReadOnly(): return
    entries=store.snippets(editor.path or '')
    if not entries:
        QMessageBox.information(window,'Snippets','Nenhum snippet ativo para esta linguagem.'); return
    labels=[f'{i+1}. {x[0]}' for i,x in enumerate(entries)]
    choice,ok=QInputDialog.getItem(window,'Insert snippet','Snippet:',labels,0,False)
    if not ok: return
    _,body,offset=entries[labels.index(choice)]
    cursor=editor.textCursor(); start=cursor.selectionStart(); cursor.insertText(body)
    cursor.setPosition(start+len(body[:offset].encode('utf-16-le',errors='surrogatepass'))//2)
    editor.setTextCursor(cursor); editor.setFocus()

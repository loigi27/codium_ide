"""MyIDE multi-language editor, compatible with the original main.py."""
import re
from pathlib import Path

import jedi
from pygments.lexers import get_lexer_for_filename, get_lexer_by_name
from pygments.lexers.special import TextLexer
from pygments.lexers.html import XmlLexer
from syntax_palette import DarkPlusStyle, styled_tokens, resolve_token_style
from pygments.util import ClassNotFound
from PySide6.QtCore import Qt, QRect, QSize, QTimer, QStringListModel, QObject, Signal, QRunnable, QThreadPool
from PySide6.QtGui import QColor, QFont, QPainter, QTextCharFormat, QSyntaxHighlighter, QTextCursor, QTextFormat
from PySide6.QtWidgets import QPlainTextEdit, QWidget, QTextEdit, QCompleter


def utf16(text):
    return len(text.encode('utf-16-le', errors='surrogatepass')) // 2


class SyntaxHighlighter(QSyntaxHighlighter):
    def __init__(self, document):
        super().__init__(document)
        self.lexer = TextLexer(stripnl=False, ensurenl=False)
        self.style = DarkPlusStyle
        self.formats = {}
        self.cache = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.rebuild)
        document.contentsChange.connect(self.changed)

    def set_theme(self, theme):
        # The UI theme must not override source-code token colors.
        self.rehighlight()

    def changed(self, *_):
        self.cache = None
        self.timer.start(250)

    def set_filename(self, filename):
        try:
            if filename and Path(filename).suffix.lower() == '.svg':
                self.lexer = XmlLexer(stripnl=False, ensurenl=False)
            else:
                self.lexer = get_lexer_for_filename(str(filename), stripnl=False, ensurenl=False) if filename else TextLexer(stripnl=False, ensurenl=False)
        except ClassNotFound:
            self.lexer = TextLexer(stripnl=False, ensurenl=False)
        self.cache = None
        self.rehighlight()
        self.timer.start(1)

    def fmt(self, token):
        if token not in self.formats:
            style = resolve_token_style(token)
            result = QTextCharFormat()
            if style['color']:
                result.setForeground(QColor('#' + style['color']))
            if style['bold']:
                result.setFontWeight(QFont.Weight.Bold)
            if style['italic']:
                result.setFontItalic(True)
            self.formats[token] = result
        return self.formats[token]

    def rebuild(self):
        doc = self.document()
        if not doc:
            return
        source = doc.toPlainText()
        # Avoid whole-document lexing on very large files.
        if len(source) > 180_000:
            return
        rows = [[] for _ in range(doc.blockCount())]
        row = col = 0
        try:
            for token, value in styled_tokens(self.lexer, source):
                parts = value.split('\n')
                for i, part in enumerate(parts):
                    if row >= len(rows):
                        break
                    size = utf16(part)
                    if size:
                        rows[row].append((col, size, token))
                    col += size
                    if i < len(parts) - 1:
                        row += 1
                        col = 0
        except Exception:
            return
        self.cache = rows
        self.rehighlight()

    def highlightBlock(self, text):
        number = self.currentBlock().blockNumber()
        if self.cache is not None and number < len(self.cache):
            for start, size, token in self.cache[number]:
                self.setFormat(start, size, self.fmt(token))
            return
        if len(text) > 12_000:
            return
        col = 0
        limit = utf16(text)
        for token, value in styled_tokens(self.lexer, text):
            size = min(utf16(value), limit - col)
            if size > 0:
                self.setFormat(col, size, self.fmt(token))
                col += size
            if col >= limit:
                break


class Gutter(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, event):
        self.editor.paint_gutter(event)


class CompletionSignals(QObject):
    ready = Signal(object, object)


class CompletionJob(QRunnable):
    def __init__(self, code, path, line, column, stamp):
        super().__init__()
        self.code, self.path, self.line, self.column, self.stamp = code, path, line, column, stamp
        self.signals = CompletionSignals()

    def run(self):
        results = {}
        try:
            script = jedi.Script(code=self.code, path=str(self.path))
            for item in script.complete(self.line, self.column)[:100]:
                results[item.name] = item.complete
        except Exception:
            pass
        self.signals.ready.emit(self.stamp, results)


class CodeEditor(QPlainTextEdit):
    PAIRS = {'(': ')', '[': ']', '{': '}', '"': '"', "'": "'"}
    completion_pool = None

    def __init__(self, parent=None):
        super().__init__(parent)
        self._path = None
        self.extension_language = ''
        self.PAIRS = dict(type(self).PAIRS)
        self.color_theme = 'dark'
        self.disk_text = ''
        self.auto_pairs = True
        self.auto_complete = True
        self.setFont(QFont('Consolas', 11))
        self.document().setDocumentMargin(7)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(' ') * 4)
        self.gutter = Gutter(self)
        self.highlighter = SyntaxHighlighter(self.document())
        self.blockCountChanged.connect(self.update_gutter)
        self.updateRequest.connect(self.scroll_gutter)
        self.cursorPositionChanged.connect(self.highlight_line)
        self.update_gutter()
        self.highlight_line()

        self.completions = {}
        self.completion_stamp = None
        self.completion_model = QStringListModel(self)
        self.completer = QCompleter(self.completion_model, self)
        self.completer.setWidget(self)
        self.completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self.completer.activated[str].connect(self.insert_completion)
        self.completion_timer = QTimer(self)
        self.completion_timer.setSingleShot(True)
        self.completion_timer.timeout.connect(self.request_completion)
        self.completion_pending = False
        self.completion_job = None
        if CodeEditor.completion_pool is None:
            CodeEditor.completion_pool = QThreadPool()
            CodeEditor.completion_pool.setMaxThreadCount(1)

    def set_theme(self, theme):
        self.color_theme = theme
        self.highlighter.set_theme(theme)
        self.highlight_line()
        self.gutter.update()

    @property
    def path(self):
        return self._path

    @path.setter
    def path(self, value):
        self._path = Path(value) if value else None
        self.highlighter.set_filename(self._path)

    def apply_extension_language(self, info):
        self.extension_language = info.get('name','')
        self.PAIRS = info.get('pairs') or dict(type(self).PAIRS)
        self.highlighter.set_filename(self.path)
        if self.extension_language and isinstance(self.highlighter.lexer, TextLexer):
            for alias in [info.get('id',''), *info.get('aliases',[])]:
                try:
                    self.highlighter.lexer = get_lexer_by_name(alias.lower(),stripnl=False,ensurenl=False)
                    self.highlighter.cache = None
                    self.highlighter.rehighlight(); self.highlighter.timer.start(1)
                    break
                except ClassNotFound: pass

    @property
    def language(self):
        if self.path and self.path.suffix.lower() == ".svg":
            return "SVG (XML)"
        return self.extension_language or self.highlighter.lexer.name

    def gutter_width(self):
        return 20 + self.fontMetrics().horizontalAdvance('9') * len(str(max(1, self.blockCount())))

    def update_gutter(self, *_):
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)
        rect = self.contentsRect()
        self.gutter.setGeometry(QRect(rect.left(), rect.top(), self.gutter_width(), rect.height()))
        self.gutter.update()

    def scroll_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_gutter()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.update_gutter()

    def paint_gutter(self, event):
        painter = QPainter(self.gutter)
        painter.fillRect(event.rect(), QColor('#090d09' if self.color_theme == 'matrix' else '#181818'))
        painter.setFont(self.font())
        block = self.firstVisibleBlock()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        while block.isValid() and top <= event.rect().bottom():
            height = round(self.blockBoundingRect(block).height())
            number = block.blockNumber()
            if block.isVisible() and top + height >= event.rect().top():
                active = number == self.textCursor().blockNumber()
                colors = ('#a5ffae', '#66876e') if self.color_theme == 'matrix' else ('#e5e5e5', '#777f8b')
                painter.setPen(QColor(colors[0 if active else 1]))
                painter.drawText(0, top, self.gutter.width() - 8, self.fontMetrics().height(), Qt.AlignmentFlag.AlignRight, str(number + 1))
            top += height
            block = block.next()

    def highlight_line(self):
        selection = QTextEdit.ExtraSelection()
        selection.format.setBackground(QColor('#122318' if self.color_theme == 'matrix' else '#222222'))
        selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
        selection.cursor = self.textCursor()
        selection.cursor.clearSelection()
        self.setExtraSelections([selection])
        self.gutter.update()

    def stamp(self):
        return (self.document().revision(), self.textCursor().position())

    def request_completion(self):
        if self.isReadOnly() or not self.hasFocus() or not self.path or self.path.suffix.lower() not in ('.py', '.pyw', '.pyi'):
            return
        if self.completion_pending or self.document().characterCount() > 100_000:
            return
        c = self.textCursor()
        # Qt cursor offsets are UTF-16, whereas Jedi counts Unicode characters.
        prefix = c.block().text().encode('utf-16-le')[:c.positionInBlock()*2].decode('utf-16-le', errors='ignore')
        job = CompletionJob(self.toPlainText(), self.path, c.blockNumber()+1, len(prefix), self.stamp())
        job.signals.ready.connect(self.show_completions)
        self.completion_job = job
        self.completion_pending = True
        self.completion_pool.start(job)

    def show_completions(self, stamp, results):
        self.completion_pending = False
        self.completion_job = None
        if stamp != self.stamp() or not self.hasFocus() or self.isReadOnly():
            return
        if not results:
            self.completer.popup().hide()
            return
        self.completion_stamp = stamp
        self.completions = results
        self.completion_model.setStringList(list(results))
        self.completer.setCompletionPrefix('')
        rect = self.cursorRect()
        rect.setWidth(max(230, self.completer.popup().sizeHintForColumn(0)+25))
        self.completer.complete(rect)
        self.completer.popup().setCurrentIndex(self.completer.completionModel().index(0,0))

    def insert_completion(self, name):
        if self.completion_stamp == self.stamp() and not self.isReadOnly():
            self.insertPlainText(self.completions.get(name, ''))

    def keyPressEvent(self, event):
        if self.isReadOnly():
            return super().keyPressEvent(event)
        key, mods, text = event.key(), event.modifiers(), event.text()
        popup = self.completer.popup()
        if popup.isVisible() and key in (Qt.Key.Key_Enter, Qt.Key.Key_Return, Qt.Key.Key_Escape, Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            event.ignore()
            return
        if key == Qt.Key.Key_Space and mods & Qt.KeyboardModifier.ControlModifier:
            self.completion_timer.stop()
            self.request_completion()
            return
        popup.hide()
        c = self.textCursor()
        before = c.block().text().encode('utf-16-le')[:c.positionInBlock()*2].decode('utf-16-le', errors='ignore')
        after = c.block().text()[len(before):]
        left, right = before[-1:], after[:1]
        plain = not (mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier))
        if plain and self.auto_pairs:
            if key == Qt.Key.Key_Backspace and not c.hasSelection() and left in self.PAIRS and self.PAIRS[left] == right:
                c.beginEditBlock(); c.deleteChar(); c.deletePreviousChar(); c.endEditBlock(); self.setTextCursor(c); return
            if not c.hasSelection() and text in self.PAIRS.values() and text == right:
                c.movePosition(QTextCursor.MoveOperation.Right); self.setTextCursor(c); return
            if text in self.PAIRS and (c.hasSelection() or not right or right.isspace() or right in ')]},;:'):
                if text in ('"', "'") and not c.hasSelection() and (left.isalnum() or left == '\\'):
                    return super().keyPressEvent(event)
                selected = c.selectedText().replace('\u2029', '\n')
                c.beginEditBlock(); c.insertText(text + selected + self.PAIRS[text]); c.movePosition(QTextCursor.MoveOperation.Left); c.endEditBlock(); self.setTextCursor(c); return
        if plain and key == Qt.Key.Key_Tab and not c.hasSelection():
            self.insertPlainText(' ' * (4 - len(before) % 4)); return
        if plain and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not c.hasSelection():
            indent = re.match(r'[ \t]*', before).group()
            extra = '    ' if before.rstrip().endswith((':', '{', '[', '(')) else ''
            c.beginEditBlock()
            c.insertText('\n' + indent + extra)
            if left in '({[' and self.PAIRS.get(left) == right:
                p = c.position(); c.insertText('\n' + indent); c.setPosition(p)
            c.endEditBlock(); self.setTextCursor(c); return
        super().keyPressEvent(event)
        if self.auto_complete and plain and (text == '.' or (text and (text.isalnum() or text == '_'))):
            self.completion_timer.start(450)
        else:
            self.completion_timer.stop()

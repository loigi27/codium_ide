"""Optional actual Qt integration test: python -m unittest test_editor_colors -v"""
import os
import unittest
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None

@unittest.skipIf(QApplication is None, 'PySide6 is not installed')
class EditorColorsTest(unittest.TestCase):
    def test_document_formats(self):
        from editor import CodeEditor
        app = QApplication.instance() or QApplication([])
        editor = CodeEditor()
        editor.path = 'example.py'
        editor.setPlainText('def greet():\n    if True:\n        print("Hello") # comment\n')
        editor.set_theme('matrix')
        editor.highlighter.rebuild()
        app.processEvents()
        def color_at(block_number, position):
            block = editor.document().findBlockByNumber(block_number)
            for run in block.layout().formats():
                if run.start <= position < run.start + run.length:
                    return run.format.foreground().color().name()
            return None
        self.assertEqual(color_at(0, 0), '#569cd6')
        self.assertEqual(color_at(0, 4), '#dcdcaa')
        self.assertEqual(color_at(1, 4), '#c586c0')
        self.assertEqual(color_at(2, 8), '#569cd6')
        self.assertEqual(color_at(2, 15), '#ce9178')
        self.assertEqual(color_at(2, 23), '#6a9955')
        editor.close()

if __name__ == '__main__':
    unittest.main()

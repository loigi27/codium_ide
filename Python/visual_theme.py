"""Neutral, compact desktop theme. Local vector assets; no network access."""
from pathlib import Path
import re
from PySide6.QtCore import QFileInfo
from PySide6.QtGui import QIcon, QPalette, QColor
from PySide6.QtWidgets import QFileIconProvider

ASSETS = Path(__file__).resolve().parent / 'myide_icons'

_icon_cache = {}

def icon(name):
    if name not in _icon_cache:
        # PNG assets are shipped pre-rendered; no Qt SVG plugin is needed.
        png = ASSETS / (name + '.png')
        svg = ASSETS / (name + '.svg')
        result = QIcon(str(png)) if png.is_file() else QIcon()
        if result.isNull() and svg.is_file():
            result = QIcon(str(svg))
        if result.isNull() and name != 'file':
            result = icon('file')
        _icon_cache[name] = result
    return _icon_cache[name]

FILE_ALIASES = {'pyw':'py','pyi':'py','jsx':'js','mjs':'js','cjs':'js','tsx':'ts','htm':'html','hpp':'cpp','hxx':'cpp','cc':'cpp','cxx':'cpp','h':'c','markdown':'md','yml':'yaml','bat':'ps1','cmd':'ps1','psm1':'ps1','bash':'sh','zsh':'sh','scss':'css','sass':'css','kts':'kt','rs':'rs','jpg':'image','jpeg':'image','png':'image','gif':'image','svg':'svg','webp':'image','ico':'image','jsonc':'json','gradle':'java'}

def file_icon(info):
    if info.isDir():
        return icon('folder')
    name = info.fileName().lower()
    suffix = info.suffix().lower()
    if name.startswith('dockerfile') or name in ('docker-compose.yml','compose.yaml','compose.yml'):
        key = 'docker'
    elif name in ('.gitignore','.gitattributes','.gitmodules'):
        key = 'git'
    else:
        key = FILE_ALIASES.get(suffix,suffix)
    candidate = 'file-' + key
    return icon(candidate if any((ASSETS / (candidate + ext)).is_file() for ext in ('.png', '.svg')) else 'file')

class FileIcons(QFileIconProvider):
    def icon(self, value):
        if isinstance(value, QFileInfo):
            return file_icon(value)
        return super().icon(value)


# Matrix is a low-glare dark theme with green accents. Language icons keep
# their original colors for quick visual identification.
MATRIX_COLORS = {'#17191d': '#090d09', '#181818': '#090d09', '#1f1f1f': '#0d150e', '#202020': '#0d150e', '#22252a': '#101c12', '#22262d': '#101c12', '#242424': '#101c12', '#252525': '#101c12', '#252930': '#101c12', '#252b35': '#101c12', '#272727': '#101c12', '#282d35': '#15251a', '#292929': '#15251a', '#292d34': '#15251a', '#2a2a2a': '#15251a', '#2b2b2b': '#15251a', '#2d3138': '#15251a', '#303030': '#1b3021', '#30343b': '#1b3021', '#30353d': '#1b3021', '#303640': '#1b3021', '#323740': '#1b3021', '#323945': '#1b3021', '#333333': '#1b3021', '#343940': '#1b3021', '#353535': '#1b3021', '#373c45': '#1b3021', '#393e47': '#1b3021', '#3a404a': '#1b3021', '#3a424e': '#1b3021', '#3b3b3b': '#1b3021', '#3c414a': '#1b3021', '#414141': '#21402a', '#454c58': '#21402a', '#4a5260': '#21402a', '#596473': '#315c3a', '#2d4764': '#20472b', '#304d70': '#20472b', '#34475d': '#20472b', '#355379': '#20472b', '#365e9a': '#1c5930', '#426baa': '#327c41', '#426fac': '#327c41', '#7199dd': '#50da76', '#7499db': '#50da76', '#75a7e8': '#50da76', '#7fa8f4': '#50da76', '#69717e': '#53745a', '#6b727d': '#53745a', '#747e8d': '#53745a', '#858585': '#76967c', '#929292': '#76967c', '#969fac': '#76967c', '#9d9d9d': '#76967c', '#9fa8b6': '#76967c', '#96c9a9': '#99efa9', '#a5c3fc': '#99efa9', '#b0b0b0': '#a4c7a8', '#b4bbc7': '#a4c7a8', '#b5b5b5': '#a4c7a8', '#c0c6d0': '#c4e6c6', '#c8c8c8': '#c4e6c6', '#cbd1da': '#c4e6c6', '#cccccc': '#c4e6c6', '#d4d4d4': '#c4e6c6', '#d5dae4': '#c4e6c6', '#d8dde5': '#c4e6c6', '#e1e4eb': '#d9f9da', '#e1e7f0': '#d9f9da', '#e4e9ef': '#d9f9da', '#e9edf4': '#d9f9da', '#edf0f5': '#d9f9da', '#edf1f7': '#d9f9da', '#edf2f9': '#d9f9da', '#edf3ff': '#d9f9da', '#eef3ff': '#d9f9da', '#f1f4f8': '#d9f9da', '#f1f5fa': '#d9f9da', '#f2f4f7': '#d9f9da', '#f3f5f8': '#d9f9da'}

def theme_color(value, theme):
    return MATRIX_COLORS.get(value.lower(), value) if theme == 'matrix' else value

def apply_theme(window, theme="matrix"):
    pal = QPalette()
    roles = QPalette.ColorRole
    for role, value in [(roles.Window,'#181818'),(roles.WindowText,'#cccccc'),(roles.Base,'#181818'),(roles.AlternateBase,'#202020'),(roles.Text,'#cccccc'),(roles.Button,'#252525'),(roles.ButtonText,'#cccccc'),(roles.Highlight,'#2d4764'),(roles.HighlightedText,'#f1f5fa'),(roles.PlaceholderText,'#858585'),(roles.ToolTipBase,'#252930'),(roles.ToolTipText,'#e1e4eb')]:
        pal.setColor(role,QColor(theme_color(value, theme)))
    window.setPalette(pal)
    qss = '''
    QMainWindow, QDialog { background: #181818; color: #cccccc; }
    QWidget { color: #cccccc; }
    QWidget#activityBar { background:#181818; border-right:1px solid #2b2b2b; }
    QWidget#explorerPanel, QWidget#assistantPanel, QStackedWidget#sidebar { background:#1f1f1f; }
    QWidget#bottomPanel { background:#181818; }
    QStackedWidget#editorStack, QWidget#welcomePanel { background:#181818; }
    QLabel#sectionTitle { color:#b4bbc7; font-size:11px; font-weight:600; }
    QLabel#workspaceTitle { background:#242424; color:#d5dae4; padding:6px 7px; font-size:11px; font-weight:600; }
    QLabel#localLabel { color:#96c9a9; font-size:11px; }
    QLabel#welcomeTitle { font-size:24px; font-weight:600; color:#edf0f5; }
    QLabel#mutedLabel { color:#929292; font-size:12px; }
    QMenuBar { background:#1f1f1f; color:#c0c6d0; padding:1px 5px; border-bottom:1px solid #2b2b2b; }
    QMenuBar::item { padding:3px 8px; background:transparent; }
    QMenuBar::item:selected, QMenuBar::item:pressed { background:#30353d; color:#f1f4f8; }
    QMenu { background:#252525; border:1px solid #3c414a; padding:4px; }
    QMenu::item { padding:6px 24px 6px 20px; }
    QMenu::item:selected { background:#34475d; color:#f3f5f8; }
    QMenu::item:disabled { color:#6b727d; }
    QMenu::separator { height:1px; background:#393e47; margin:4px 8px; }
    QToolBar { background:#1f1f1f; border:0; spacing:3px; padding:2px 6px; }
    QToolBar::separator { width:1px; background:#343940; margin:3px 4px; }
    QToolButton, QPushButton { color:#cbd1da; background:#2a2a2a; border:1px solid #373c45; border-radius:4px; padding:5px 9px; }
    QToolButton:hover, QPushButton:hover { background:#323740; border-color:#4a5260; color:#f2f4f7; }
    QToolButton:pressed, QPushButton:pressed { background:#22262d; }
    QToolButton:disabled, QPushButton:disabled { color:#69717e; background:#22252a; border-color:#2d3138; }
    QToolButton#activityButton { background:transparent; border:none; border-radius:0; padding:0; }
    QToolButton#activityButton:hover { background:#292929; border-left:2px solid #7fa8f4; }
    QToolButton#activityButton:disabled { background:transparent; }
    QPushButton#iconButton { background:transparent; border:0; padding:3px; }
    QPushButton#iconButton:hover { background:#303640; }
    QPushButton#primaryButton { color:#eef3ff; background:#365e9a; border:1px solid #426baa; padding:7px; font-weight:600; }
    QPushButton#primaryButton:hover { background:#426fac; }
    QPushButton#primaryButton:disabled { background:#292929; color:#747e8d; border-color:#323945; }
    QPushButton#welcomeAction { background:transparent; color:#a5c3fc; border:0; padding:6px 10px; text-align:left; }
    QPushButton#welcomeAction:hover { background:#252b35; }
    QTreeView, QListWidget, QListView { background:#1f1f1f; border:0; color:#c8c8c8; outline:0; show-decoration-selected:1; }
    QTreeView::item, QListWidget::item { min-height:19px; padding:1px 2px; border:0; }
    QTreeView::item:hover, QListWidget::item:hover { background:#272727; }
    QTreeView::item:selected, QListWidget::item:selected, QListView::item:selected { background:#30343b; color:#edf3ff; }
    QTreeView::branch:closed:has-children { image:url("@ASSET@/chevron-right.png"); }
    QTreeView::branch:open:has-children { image:url("@ASSET@/chevron.png"); }
    QLineEdit, QComboBox, QSpinBox { background:#202020; color:#d8dde5; border:1px solid #353535; border-radius:4px; padding:3px 6px; selection-background-color:#355379; }
    QLineEdit:focus, QComboBox:focus, QSpinBox:focus { border-color:#7199dd; }
    QComboBox::drop-down { subcontrol-origin:padding; subcontrol-position:top right; width:22px; border:0; }
    QComboBox::down-arrow { image:url("@ASSET@/chevron.png"); width:15px; height:15px; }
    QComboBox QAbstractItemView { background:#272727; border:1px solid #454c58; selection-background-color:#34475d; }
    QPlainTextEdit { background:#181818; color:#d4d4d4; border:0; selection-background-color:#304d70; selection-color:#edf2f9; }
    QPlainTextEdit#chatHistory { background:#1f1f1f; border:0; padding:5px 1px; }
    QPlainTextEdit#composer { background:#202020; border:1px solid #3a404a; border-radius:6px; padding:7px; }
    QPlainTextEdit#composer:focus { border-color:#7199dd; }
    QPlainTextEdit#panelOutput { background:#181818; }
    QTabWidget::pane { border:0; background:#181818; }
    QTabBar { background:#1f1f1f; }
    QTabBar::tab { background:#202020; color:#9fa8b6; padding:5px 11px; border:0; border-right:1px solid #292d34; }
    QTabBar::tab:hover { color:#e4e9ef; background:#282d35; }
    QTabBar::tab:selected { background:#181818; color:#edf1f7; border-top:2px solid #75a7e8; padding-top:3px; }
    QTabBar::close-button { image:url("@ASSET@/close.png"); width:13px; height:13px; border-radius:3px; }
    QTabBar::close-button:hover { background:#3a424e; }
    QTabWidget#panelTabs QTabBar::tab { background:#181818; border:0; color:#969fac; padding:7px 12px; font-size:11px; }
    QTabWidget#panelTabs QTabBar::tab:selected { color:#e9edf4; border-bottom:2px solid #75a7e8; padding-bottom:5px; }
    QSplitter::handle { background:#303030; }
    QSplitter::handle:horizontal { width:3px; }
    QSplitter::handle:vertical { height:3px; }
    QSplitter::handle:hover { background:#7499db; }
    QScrollBar:vertical { background:#17191d; width:10px; margin:0; border:0; }
    QScrollBar:horizontal { background:#17191d; height:10px; margin:0; border:0; }
    QScrollBar::handle:vertical, QScrollBar::handle:horizontal { background:#414141; border-radius:3px; min-height:25px; min-width:25px; }
    QScrollBar::handle:hover { background:#596473; }
    QScrollBar::add-line, QScrollBar::sub-line { width:0; height:0; }
    QScrollBar::add-page, QScrollBar::sub-page { background:transparent; }
    QStatusBar { background:#202020; color:#b0b0b0; border-top:1px solid #303030; font-size:11px; }
    QStatusBar::item { border:0; }
    QStatusBar QLabel { background:transparent; color:#b0b0b0; }
    QToolTip { background:#282d35; color:#e1e7f0; border:1px solid #454c58; padding:4px; }
    '''
    qss += """
    QLabel#breadcrumbs { padding:4px 12px; color:#9d9d9d; background:#181818; border-bottom:1px solid #252525; font-size:11px; }
    QWidget#assistantComposer { background:#202020; border:1px solid #3b3b3b; border-radius:6px; }
    QPlainTextEdit#composer { border:0; background:#202020; padding:5px; }
    QPlainTextEdit#composer:focus { border:0; }
    QToolButton#activityButton:checked { background:#252525; border-left:2px solid #75a7e8; }
    QToolButton#activityButton:hover { background:#292929; }
    QToolButton#compactTool { border:0; background:transparent; padding:3px; }
    QToolButton#compactTool:hover { background:#333333; }
    QToolButton#compactTool:checked { background:#252525; color:#75a7e8; }
    QLabel#statusSegment { color:#b5b5b5; padding:0 6px; font-size:11px; }
    QStatusBar { min-height:22px; max-height:24px; }
    QTabWidget#panelTabs QTabBar::tab { padding:4px 12px; }
    QTabWidget#panelTabs QTabBar::tab:selected { padding-bottom:2px; }
    QScrollBar:vertical { width:8px; }
    QScrollBar:horizontal { height:8px; }
    """
    qss = re.sub(r'#[0-9a-fA-F]{6}\b', lambda match: theme_color(match.group(), theme), qss)
    window.setStyleSheet(qss.replace('@ASSET@', ASSETS.as_posix()))

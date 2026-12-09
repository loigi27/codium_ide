"""Dark+ inspired token palette for the native MyIDE editor (no VS Code runtime)."""
from pygments.style import Style
from pygments.token import (Token, Text, Whitespace, Comment, Keyword, Name,
                            String, Number, Operator, Punctuation, Error, Generic)

CONTROL = Keyword.ControlFlow
CONTROL_WORDS = frozenset('if elif else elseif for foreach while do switch case default match try except catch finally raise throw return yield break continue pass with as in async await import from'.split())

class DarkPlusStyle(Style):
    background_color = '#181818'
    default_style = ''
    styles = {
        Token: '#d4d4d4', Text: '#d4d4d4', Whitespace: '#d4d4d4',
        Comment: '#6a9955', Comment.Preproc: '#c586c0',
        Keyword: '#569cd6', CONTROL: '#c586c0',
        Keyword.Type: '#4ec9b0', Keyword.Constant: '#569cd6',
        Keyword.Namespace: '#c586c0', Keyword.Pseudo: '#569cd6',
        Name: '#9cdcfe', Name.Function: '#dcdcaa',
        Name.Class: '#4ec9b0', Name.Namespace: '#4ec9b0',
        Name.Builtin: '#569cd6', Name.Builtin.Pseudo: '#569cd6',
        Name.Decorator: '#dcdcaa', Name.Exception: '#4ec9b0',
        Name.Constant: '#4fc1ff', Name.Tag: '#569cd6',
        Name.Attribute: '#9cdcfe', Name.Label: '#dcdcaa',
        Name.Entity: '#d7ba7d', String: '#ce9178',
        String.Escape: '#d7ba7d', String.Interpol: '#569cd6',
        String.Regex: '#d16969', Number: '#b5cea8',
        Operator: '#d4d4d4', Operator.Word: '#569cd6',
        Punctuation: '#d4d4d4', Generic.Heading: 'bold #569cd6',
        Generic.Subheading: 'bold #569cd6', Generic.Emph: 'italic',
        Generic.Strong: 'bold', Generic.Inserted: '#b5cea8',
        Generic.Deleted: '#ce9178', Error: '#f44747',
    }


def styled_tokens(lexer, source):
    """Use lexical categories first; only refine genuine keyword tokens."""
    for token, value in lexer.get_tokens(source):
        if token in Keyword and value in CONTROL_WORDS:
            token = CONTROL
        yield token, value


def resolve_token_style(token):
    """Resolve exact token styles, falling back only for unknown subtypes."""
    while token is not None:
        try:
            return DarkPlusStyle.style_for_token(token)
        except KeyError:
            token = token.parent
    return DarkPlusStyle.style_for_token(Token)

import unittest
from pygments.lexers import get_lexer_by_name
from syntax_palette import DarkPlusStyle, styled_tokens, resolve_token_style
from pygments.token import Keyword, Name, Token

class PaletteTests(unittest.TestCase):
    def colors(self, language, source):
        lexer = get_lexer_by_name(language, stripnl=False, ensurenl=False)
        return [(value, resolve_token_style(token)['color'])
                for token, value in styled_tokens(lexer, source)]
    def test_resolves_distinct_editor_colors(self):
        self.assertEqual(resolve_token_style(Keyword.ControlFlow)['color'], 'c586c0')
        self.assertEqual(resolve_token_style(Keyword)['color'], '569cd6')
        self.assertEqual(resolve_token_style(Name.Builtin)['color'], '569cd6')
        self.assertEqual(resolve_token_style(Token)['color'], 'd4d4d4')
    def test_unknown_subtype(self):
        self.assertEqual(resolve_token_style(Keyword.ControlFlow.MyIDEUnknown)['color'], 'c586c0')
    def test_control(self):
        result = self.colors('python','if True:\n    pass\nelif False:\n    pass\nelse:\n    pass')
        for word in ('if','elif','else','pass'):
            self.assertIn((word,'c586c0'), result)
    def test_definition_and_builtin(self):
        result = self.colors('python','def greet(name):\n    print(name)')
        for word,color in [('def','569cd6'),('greet','dcdcaa'),('print','569cd6'),('name','9cdcfe')]:
            self.assertIn((word,color),result)
    def test_string_comment(self):
        result = self.colors('python','print("if") # else')
        self.assertIn(('if','ce9178'),result)
        self.assertIn(('# else','6a9955'),result)
    def test_numbers(self):
        self.assertIn(('42','b5cea8'),self.colors('python','x = 42'))
    def test_javascript(self):
        self.assertIn(('if','c586c0'),self.colors('javascript','if (x) { return 1; }'))
    def test_csharp(self):
        self.assertIn(('if','c586c0'),self.colors('csharp','if (x) { return; }'))
    def test_html(self):
        self.assertIn(('div','569cd6'),self.colors('html','<div>text</div>'))
    def test_multiline(self):
        result = self.colors('python','x = """hello\nif\nelse\n"""')
        self.assertFalse(any(c=='c586c0' for _,c in result))
    def test_plain_text(self):
        self.assertIn(('if else print','d4d4d4'),self.colors('text','if else print'))

if __name__ == '__main__': unittest.main()

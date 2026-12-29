from pygments.lexers import get_lexer_for_filename
from pygments.token import Comment, Keyword, Literal, Name, Operator, Token
from pygments.util import ClassNotFound

WIDEST = 240
KINDS = (
    (Comment, "c"),
    (Literal.String.Doc, "c"),
    (Literal.String, "s"),
    (Literal.Number, "n"),
    (Keyword.Constant, "n"),
    (Keyword.Type, "t"),
    (Keyword, "k"),
    (Operator.Word, "k"),
    (Name.Tag, "k"),
    (Name.Function, "f"),
    (Name.Decorator, "f"),
    (Name.Attribute, "f"),
    (Name.Class, "t"),
    (Name.Builtin, "t"),
    (Name.Exception, "t"),
)

Piece = tuple[str, str]


def kind_of(token: type[Token]) -> str:
    return next((name for kind, name in KINDS if token in kind), "")


def plain(text: str) -> list[list[Piece]]:
    return [[("", line)] for line in text.split("\n")]


def coloured(path: str, text: str) -> list[list[Piece]]:
    try:
        lexer = get_lexer_for_filename(path, text, stripnl=False, ensurenl=False)
    except ClassNotFound:
        return plain(text)
    text = text.removeprefix("\ufeff")
    lines: list[list[Piece]] = [[]]
    for token, value in lexer.get_tokens(text):
        kind = kind_of(token)
        for number, part in enumerate(value.split("\n")):
            if number:
                lines.append([])
            if part and lines[-1] and lines[-1][-1][0] == kind:
                lines[-1][-1] = (kind, lines[-1][-1][1] + part)
            elif part:
                lines[-1].append((kind, part))
    whole = "\n".join("".join(part for _, part in line) for line in lines)
    return lines if whole == text else plain(text)


def cut(line: list[Piece]) -> list[Piece]:
    kept, left = [], WIDEST
    for kind, part in line:
        if left <= 0:
            return [*kept, ("", "…")]
        kept.append((kind, part[:left]))
        left -= len(part)
    return kept

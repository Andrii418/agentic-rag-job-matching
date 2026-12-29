import pytest

from requisight.ink import WIDEST, coloured, cut

PYTHON = 'def total(prices):\n    """Adds."""\n    return sum(prices) + 1  # net\n'


def text_of(lines):
    return "\n".join("".join(part for _, part in line) for line in lines)


def test_code_is_coloured_by_its_kind():
    pieces = {part.strip(): kind for line in coloured("shop/total.py", PYTHON) for kind, part in line}
    assert (pieces["def"], pieces["total"], pieces["return"], pieces["sum"]) == ("k", "f", "k", "t")
    assert (pieces['"""Adds."""'], pieces["1"], pieces["# net"]) == ("c", "n", "c")


@pytest.mark.parametrize(
    ("path", "text"),
    [
        ("shop/total.py", PYTHON),
        ("web/app.tsx", "export const App = () => <p>{total}</p>;\n\n"),
        ("Dockerfile", "FROM python:3.13\nRUN pip install ."),
        ("notes.unknown", "no colours\nfor this file"),
        ("empty.py", ""),
    ],
)
def test_colours_never_change_the_text(path, text):
    lines = coloured(path, text)
    assert text_of(lines) == text
    assert len(lines) == text.count("\n") + 1


def test_very_long_lines_are_cut():
    line = [("k", "return "), ("s", "x" * 500), ("", ";")]
    kept = cut(line)
    assert kept[-1] == ("", "…")
    assert sum(len(part) for _, part in kept) == WIDEST + 1
    assert cut(line[:1]) == line[:1]

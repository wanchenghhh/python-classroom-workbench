from collections import defaultdict
import builtins
from io import StringIO
from keyword import iskeyword
import token
import tokenize

from app.schemas import CodeSpan


def python_syntax(source: str) -> dict[int, list[CodeSpan]]:
    """Tokenize source for display, with line and Unicode character offsets."""
    text = source.replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    spans = defaultdict(list)
    previous = ""
    try:
        for item in tokenize.generate_tokens(StringIO(text).readline):
            kind = None
            if item.type == token.NAME:
                if iskeyword(item.string):
                    kind = "keyword"
                elif previous in {"def", "class"}:
                    kind = "definition"
                elif previous != "." and item.string in vars(builtins):
                    kind = "builtin"
            elif item.type == token.STRING or token.tok_name[item.type].startswith("FSTRING_"):
                kind = "string"
            elif item.type == tokenize.COMMENT:
                kind = "comment"
            elif item.type == token.NUMBER:
                kind = "number"
            previous = item.string
            if not kind:
                continue
            first_line, first_column = item.start
            last_line, last_column = item.end
            for number in range(first_line, min(last_line, len(lines)) + 1):
                start = first_column if number == first_line else 0
                end = last_column if number == last_line else len(lines[number - 1])
                if end > start:
                    spans[number].append(CodeSpan(start=start, end=end, kind=kind))
    except (SyntaxError, tokenize.TokenError):
        # A classroom snippet can be incomplete. Keep the recognized tokens and original text.
        pass
    return dict(spans)

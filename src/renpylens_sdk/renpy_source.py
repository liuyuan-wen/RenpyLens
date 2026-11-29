"""Generic source token navigation; no Character selection or discovery policy."""
import io
import re
import tokenize

_IGNORED_TOKEN_TYPES = {
    tokenize.ENCODING,
    tokenize.INDENT,
    tokenize.DEDENT,
    tokenize.NEWLINE,
    tokenize.NL,
}

def _line_offsets(text: str) -> list[int]:
    offsets = [0]
    for match in re.finditer("\n", text):
        offsets.append(match.end())
    return offsets

def _absolute_offset(offsets: list[int], position: tuple[int, int]) -> int:
    row, column = position
    return offsets[row - 1] + column

def _find_closing_parenthesis(text: str, opening: int) -> int | None:
    depth = 0
    quote = ""
    triple = False
    escaped = False
    comment = False
    index = opening
    while index < len(text):
        char = text[index]
        if comment:
            if char == "\n":
                comment = False
            index += 1
            continue
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif triple and text.startswith(quote * 3, index):
                quote = ""
                triple = False
                index += 2
            elif not triple and char == quote:
                quote = ""
            index += 1
            continue
        if char == "#":
            comment = True
        elif char in {"'", '"'}:
            quote = char
            triple = text.startswith(char * 3, index)
            if triple:
                index += 2
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index
        index += 1
    return None

def _tokenize(text: str, check=lambda: None) -> list[tokenize.TokenInfo]:
    tokens: list[tokenize.TokenInfo] = []
    generator = tokenize.generate_tokens(io.StringIO(text).readline)
    try:
        for index, token in enumerate(generator):
            if index % 256 == 0: check()
            tokens.append(token)
    except (IndentationError, tokenize.TokenError):
        pass
    return tokens

def _previous_significant(tokens: list[tokenize.TokenInfo], index: int):
    for position in range(index - 1, -1, -1):
        token = tokens[position]
        if token.type not in _IGNORED_TOKEN_TYPES and token.type != tokenize.COMMENT:
            return token
    return None

def _next_significant(tokens: list[tokenize.TokenInfo], index: int):
    for position in range(index + 1, len(tokens)):
        token = tokens[position]
        if token.type not in _IGNORED_TOKEN_TYPES and token.type != tokenize.COMMENT:
            return token
    return None

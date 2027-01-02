"""Markdown inline ranges in Python character offsets. The input stays untouched."""
import re


_ESCAPE = r"\\[!-/:-@\[-\x60{-~]"
# A backslash inside a code span is literal, even just before its closing tick.
_PAIRS = re.compile(r"\\[\\\[\]()]|\x60+|[\[\]()]")
_TOKEN = re.compile(_ESCAPE + r"|\x60+|\*+|_+|~+|=+|!?\[|<[^<>\n]*>|https?://|www\.", re.I)
_DEST = re.compile(r"""[ \t]*(<[^<>\s]+>|[^\s<>]+)(?:[ \t]+(?:"[^"]*"|'[^']*'))?[ \t]*""")
_DOUBLE = {"*": "bold", "_": "bold", "~": "strike", "=": "mark"}


def _pairs(text):
    """Index matching brackets and equal backtick runs once, even for malformed input."""
    closing, ticks = {}, {}
    stacks = {"[": [], "(": []}
    for token in _PAIRS.finditer(text):
        mark = token[0]
        if mark.startswith("\\"):
            continue
        if mark in stacks:
            stacks[mark].append(token.start())
        elif mark in ("]", ")"):
            stack = stacks["[" if mark == "]" else "("]
            if stack:
                closing[stack.pop()] = token.start()
        else:
            if mark in ticks:
                closing[ticks[mark]] = token.start()
            ticks[mark] = token.start()
    return closing


def _target(dest, links):
    match = _DEST.fullmatch(dest)
    if match:
        raw = match[1]
        if raw.startswith("<"):
            raw = raw[1:-1]
        hit = next(links(raw), None)
        if hit and hit[:2] == (0, len(raw)):
            return hit[2]
    return None


def parse_inline(text, links):
    """Return (kind, start, exclusive end, URL or None). No HTML or image handling."""
    if not _TOKEN.search(text):
        return []
    spans = []
    pairs = _pairs(text)
    urls = {a: (b, url) for a, b, url in links(text)}

    def wrap(kind, start, left, right, stop, value=None):
        spans.extend((("hide", start, left, None), (kind, left, right, value),
                      ("hide", right, stop, None)))

    def scan(pos, end, allow_links):
        stack = []
        while token := _TOKEN.search(text, pos, end):
            start, pos = token.span()
            mark = token[0]
            char = mark[0]
            if char == "\\":
                spans.append(("hide", start, start+1, None))
            elif char == "\x60":
                close = pairs.get(start, end)
                if close < end:
                    pad = int(text[pos] == text[close-1] == " " and bool(text[pos:close].strip()))
                    wrap("code", start, pos+pad, close-pad, close+len(mark))
                    pos = close + len(mark)
            elif char in _DOUBLE:
                # Allow adjoining Chinese words, but leave file_and_variable_names alone.
                before = text[start-1] if start else " "
                after = text[pos] if pos < end else " "
                if char == "_" and all(c.isascii() and c.isalnum() for c in (before, after)):
                    continue
                if (char in "~=" and len(mark) != 2) or len(mark) > 3:
                    continue
                if not before.isspace():
                    while stack and stack[-1][0] == char and start < pos:
                        # In **中文*重点*** the middle star opens an inner span.
                        # Prefer that interpretation over splitting an existing pair.
                        if (before.isalnum() and after.isalnum()
                                and {pos-start, stack[-1][2]-stack[-1][1]} == {1, 2}):
                            break
                        _, left, right = stack.pop()
                        n = min(right-left, pos-start, 2)
                        kind = _DOUBLE[char] if n == 2 else "italic"
                        wrap(kind, right-n, right, start, start+n)
                        if right-n > left:
                            stack.append((char, left, right-n))
                        start += n
                if start < pos and not after.isspace():
                    stack.append((char, start, pos))
            elif allow_links and mark in ("[", "!["):
                close = pairs.get(pos-1, end)
                if close+1 >= end or text[close+1] != "(":
                    continue
                stop = pairs.get(close+1, end)
                if stop >= end:
                    continue
                # Invalid targets and images remain literal, including URLs inside them.
                if char == "[" and pos < close:
                    url = _target(text[close+2:stop], links)
                    if url:
                        wrap("link", start, pos, close, stop+1, url)
                        scan(pos, close, False)
                pos = stop+1
            elif allow_links and char == "<":
                hit = urls.get(start+1)
                if hit and hit[0] == pos-1:
                    wrap("link", start, start+1, pos-1, pos, hit[1])
            elif allow_links and start in urls:
                stop, url = urls[start]
                # A plain URL inside emphasis may include the closing delimiter.
                if stack:
                    delimiter, left, right = stack[-1]
                    n = right-left
                    if text.endswith(delimiter*n, start, stop):
                        clean = _target(text[start:stop-n], links)
                        if clean:
                            stop, url = stop-n, clean
                spans.append(("link", start, stop, url))
                pos = stop

    scan(0, len(text), True)
    return sorted(spans, key=lambda item: item[1])

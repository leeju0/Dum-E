import re
import unicodedata

from .common import UNPAIRED_SURROGATE
from .runtime import read_json_object

MAX_INLINE_QUOTE_CHARS = 120
ORDERED_LIST_MARKER = re.compile(r"^[ \t]*\d{1,3}[.)][ \t]+", re.MULTILINE)
DELIMITED_LITERAL = re.compile(
    r'```[^\n]*\n(.*?)```|~~~[^\n]*\n(.*?)~~~|`+([^`\n]+)`+|"([^"\n]+)"'
    r"|“([^”\n]+)”|(?<![A-Za-z0-9_])'([^'\n]+)'(?![A-Za-z])|‘([^’\n]+)’",
    re.DOTALL,
)
DOUBLE_QUOTE_MARK = re.compile(r'["“”]')
SENTENCE_END = re.compile(r"[.!?…。！？](?=\s|$)")
STRUCTURED_LITERAL = re.compile(
    r"""
    https?://(?:[^\s<>"'`()\[\]]|\([^\s<>"'`()]*\)|\[[a-fA-F\d:]+\])+ # URLs
    | [A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}    # Email addresses
    | (?<![\w~./-]) (?:~?/|(?:\.\.?/)+|[\w.-]+/)        # Absolute, home, and relative paths
      [\w.-]+(?:/[\w.-]+)*/?
    | (?<![A-Za-z0-9_.,:/-]) [+-]?\d+(?:[.,]\d+)*(?:[eE][+-]?\d+)? # Values with units
      [ \t]*(?:[kKMGTPE]i?B(?:/s)?|[numµμ]?s|m(?:m|in)?|cm|km|[kMGTµμm]?g|[kMGT]?Hz|[kMGT]?W
      |[kMGT]?[bB](?:ps|/s)|[mµμk]?[ALV]|rpm|fps|h|hr|hrs|kg|lb|lbs|oz|°[CF]|%)
      (?![A-Za-z0-9_])
    | (?<![A-Za-z0-9_]) [+-]?(?=[A-Za-z0-9_.,:/-]*\d)  # Numbers, dates, and IDs with digits
      [A-Za-z0-9_]+(?:[.,:/-][A-Za-z0-9_]+)*%?
    | (?<![A-Za-z0-9_])                                # Code identifiers and hyphenated IDs
      (?:[A-Za-z_][A-Za-z0-9]*_[A-Za-z0-9_]+|[A-Z]+(?:-[A-Z]+)+)(?![A-Za-z0-9_])
    """,
    re.VERBOSE,
)
CAPITALIZED_NAME = re.compile(r"(?<![A-Za-z])(?:[A-Z][a-z]+\s+)+[A-Z][a-z]+(?![A-Za-z])")


def source_language(text):
    # Script metadata only. Never infer intent or rewrite a message from its wording.
    prose = STRUCTURED_LITERAL.sub(" ", DELIMITED_LITERAL.sub(" ", text))
    scripts = {unicodedata.name(ch, "").split(" ", 1)[0] for ch in prose if ch.isalpha()}
    if "HANGUL" in scripts:
        return "Korean"
    if scripts == {"LATIN"}:
        return "the original language using the Latin alphabet"
    return None


def read_summary(output, original, allow_quotes, required_literals=None):
    decoded = read_json_object(output)
    if decoded is None:
        return {}
    if required_literals is not None and decoded.get("required_literals") == required_literals:
        del decoded["required_literals"]
    if not decoded.keys() <= original.keys():
        return {}
    accepted = {}
    for role, text in original.items():
        candidate = decoded.get(role)
        if not isinstance(candidate, str) or UNPAIRED_SURROGATE.search(candidate):
            continue
        candidate = candidate.strip()
        if role == "assistant" and not text.strip() and not candidate:
            accepted[role] = candidate
            continue
        candidate = normalize_inline_quotes(text, candidate, allow_quotes)
        if candidate is None:
            continue
        if not text.strip() or not candidate or not is_distinct_summary(text, candidate):
            continue
        if source_language(text) == "Korean" and source_language(candidate) != "Korean":
            continue
        if not preserves_literals(text, candidate):
            continue
        accepted[role] = candidate
    return accepted


def normalize_inline_quotes(source, candidate, allow_quotes):
    parts = []
    start = 0
    for literal in DELIMITED_LITERAL.finditer(candidate):
        prose = candidate[start:literal.start()]
        if DOUBLE_QUOTE_MARK.search(prose):
            return None
        parts.append(prose)
        value = literal.group(literal.lastindex)
        if literal.lastindex <= 3:
            if DOUBLE_QUOTE_MARK.search(value) and value not in source:
                return None
            parts.append(literal[0])
        else:
            if (
                not allow_quotes or not value.strip() or len(value) > MAX_INLINE_QUOTE_CHARS
                or value not in source or len(value.splitlines()) != 1 or DOUBLE_QUOTE_MARK.search(value)
            ):
                return None
            line_start = candidate.rfind("\n", 0, literal.start()) + 1
            before = candidate[line_start:literal.start()]
            after = candidate[literal.end():].partition("\n")[0]
            before = SENTENCE_END.split(DELIMITED_LITERAL.sub(" ", before))[-1]
            after = SENTENCE_END.split(DELIMITED_LITERAL.sub(" ", after), maxsplit=1)[0]
            if candidate[line_start:].lstrip().startswith(">") or not any(
                character.isalnum() for character in before + after
            ):
                return None
            parts.append(f'"{value}"')
        start = literal.end()
    tail = candidate[start:]
    if DOUBLE_QUOTE_MARK.search(tail):
        return None
    parts.append(tail)
    return "".join(parts)


def normalized_utterance(text):
    return " ".join(text.split()).strip(".!?~…。！？ ")


def is_distinct_summary(source, candidate):
    original = normalized_utterance(source)
    if original == normalized_utterance(candidate):
        return False
    if not DELIMITED_LITERAL.fullmatch(source.strip()) and any(
        match.lastindex <= 3 and normalized_utterance(match.group(match.lastindex)) == original
        for match in DELIMITED_LITERAL.finditer(candidate)
    ):
        return False

    return True


def structured_literals(text):
    for match in STRUCTURED_LITERAL.findall(ORDERED_LIST_MARKER.sub("", text)):
        yield match.rstrip(".,;!")


def quoted_literals(text):
    return (match.group(match.lastindex) for match in DELIMITED_LITERAL.finditer(text))


def preserves_literals(original, candidate):
    expected = set(structured_literals(original))
    actual = set(structured_literals(candidate))
    # A path may be followed immediately by a non-ASCII grammatical suffix.
    for value in expected - actual:
        if "/" not in value or not value.isascii():
            continue
        for token in actual - expected:
            suffix = token[len(value):]
            if token.startswith(value) and suffix.isalpha() and all(not c.isascii() for c in suffix):
                actual.remove(token)
                actual.add(value)
                break
    if expected != actual:
        return False
    if any(
        not re.search(rf"(?<![A-Za-z]){re.escape(name)}(?![A-Za-z])", candidate)
        for name in CAPITALIZED_NAME.findall(original)
    ):
        return False
    for value in quoted_literals(original):
        literal = re.escape(value)
        if not re.search(rf"(?<![A-Za-z0-9_]){literal}(?![A-Za-z0-9_])", candidate):
            return False
    return True

import re

from .common import KOREAN_PROSE, UNPAIRED_SURROGATE
from .runtime import read_json_object

MAX_INLINE_QUOTE_CHARS = 120
ORDERED_LIST_MARKER = re.compile(r"^[ \t]*\d{1,3}[.)][ \t]+", re.MULTILINE)
PATH_PARTICLE = re.compile(r"(?<=[A-Za-z0-9_.-])(?:에서|으로|까지|[은는이가을를의에도와과로])$")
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
      |[kMGT]?[bB](?:ps|/s)|[mµμk]?[ALV]|rpm|fps|h|hr|hrs|kg|lb|lbs|oz|°[CF]|%
      |퍼센트|밀리초|마이크로초|나노초|바이트|킬로그램|개|명|건|회|분|초|달러|원|시간)
      (?![A-Za-z0-9_])
    | (?<![A-Za-z0-9_]) [+-]?(?=[A-Za-z0-9_.,:/-]*\d)  # Numbers, dates, and IDs with digits
      [A-Za-z0-9_]+(?:[.,:/-][A-Za-z0-9_]+)*%?
    | (?<![A-Za-z0-9_])                                # Code identifiers and hyphenated IDs
      (?:[A-Za-z_][A-Za-z0-9]*_[A-Za-z0-9_]+|[A-Z]+(?:-[A-Z]+)+)(?![A-Za-z0-9_])
    """,
    re.VERBOSE,
)
CAPITALIZED_NAME = re.compile(r"(?<![A-Za-z])(?:[A-Z][a-z]+\s+)+[A-Z][a-z]+(?![A-Za-z])")
ISO_DATE = re.compile(r"(?<![0-9-])([0-9]{4})-([0-9]{2})-([0-9]{2})(?![0-9-])")
KOREAN_DATE = re.compile(
    r"(?<![0-9])([0-9]{4})[ \t]*년[ \t]*([0-9]{1,2})[ \t]*월[ \t]*([0-9]{1,2})[ \t]*일(?![간째치])"
)
KOREAN_REPEATED_TOPIC = re.compile(r"([가-힣]+)[ \t]*아[냐나][ \t]+\1[~.!?…。！？]*")
KOREAN_COPULA = re.compile(r"([가-힣])입니다(?=[.!?。](?:\s|$)|$)")
REPORTED_KOREAN_ENDING = re.compile(
    r"(?:(?:말|설명|표현|언급|요청|질문|질의|답변|응답|답|제안|권유|추천|안내|인사|감사|"
    r"공유|전달|진술|보고|정리|강조|동의|거절|사과|요구|확인|지시|기록|부탁|문의)"
    r"(?:함|했음|했다|하였다|했습니다|하였습니다)|"
    r"(?:라고|다고|냐고|자고) (?:함|했음|했다|하였다|했습니다|하였습니다)|"
    r"알림|알렸다|덧붙임|덧붙였다|밝힘|밝혔다|알려 ?(?:줌|줬다|주었다)|"
    r"나타(?:냄|냈음|냈다|내었다|냈습니다|내었습니다)|예시로 (?:듦|들었음|들었다|들었습니다)|"
    r"물음|물었다|물었습니다|물어 ?(?:봄|봤음|봤다|보았음|보았다|봤습니다|보았습니다))$"
)
ENGLISH_PROSE = re.compile(
    r"\bI\b|(?i:\b(?:the|you|your|my|we|our|please|and|with|for|before|could|would|should|"
    r"hello|hi|thanks|yes|maybe)\b)"
)
REPORTED_ENGLISH = re.compile(
    r"^(?:(?:the )?(?:user|assistant|speaker|they)\s+)?"
    r"(?:said|stated|wrote|described|noted|mentioned|explained|shared|expressed|asked|requested|"
    r"wondered|answered|replied|responded|suggested|recommended|advised|greeted|thanked|apologized|"
    r"confirmed|reported|acknowledged|agreed|disagreed|declined|offered|proposed|indicated|"
    r"clarified|warned|summarized|emphasized|promised|wanted|added)\b\s+\S",
    re.IGNORECASE,
)


def source_language(text):
    prose = STRUCTURED_LITERAL.sub(" ", DELIMITED_LITERAL.sub(" ", text))
    if KOREAN_PROSE.search(prose):
        return "Korean"
    if ENGLISH_PROSE.search(prose):
        return "English"
    return None


def read_summary(output, original, languages, allow_quotes, required_literals=None):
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
        utterance = text.strip()
        if role == "user" and (repeated := KOREAN_REPEATED_TOPIC.fullmatch(utterance)):
            if allow_quotes and len(utterance) <= MAX_INLINE_QUOTE_CHARS:
                candidate = f'"{utterance}"라고 말함.'
            else:
                topic = repeated[1]
                particle = "을" if has_final_consonant(topic[-1]) else "를"
                candidate = f"{topic}{particle} 반복해 언급함."
        candidate = normalize_inline_quotes(text, candidate, allow_quotes)
        if candidate is None:
            continue
        candidate = restore_iso_dates(text, candidate)
        if languages[role] == "Korean" and normalized_utterance(text) != normalized_utterance(candidate):
            candidate = report_korean_copulas(candidate)
        if not text.strip() or not candidate or not is_reported_summary(text, candidate, languages[role]):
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


def rewrite_unquoted(text, rewrite):
    parts = []
    start = 0
    for literal in DELIMITED_LITERAL.finditer(text):
        parts.append(rewrite(text[start:literal.start()]))
        parts.append(literal[0])
        start = literal.end()
    parts.append(rewrite(text[start:]))
    return "".join(parts)


def restore_iso_dates(source, candidate):
    def date_parts(match):
        return tuple(map(int, match.groups()))

    dates = {date_parts(match): match[0] for match in ISO_DATE.finditer(source)}
    if not dates:
        return candidate
    return rewrite_unquoted(candidate, lambda prose: KOREAN_DATE.sub(
        lambda match: dates.get(date_parts(match), match[0]), prose,
    ))


def normalized_utterance(text):
    return " ".join(text.split()).strip(".!?~…。！？ ")


def has_final_consonant(character):
    return (ord(character) - ord("가")) % 28 != 0


def report_korean_copulas(text):
    def replace(match):
        particle = "이라고" if has_final_consonant(match[1]) else "라고"
        return f"{match[1]}{particle} 설명함"

    return rewrite_unquoted(text, lambda prose: KOREAN_COPULA.sub(replace, prose))


def is_reported_summary(source, candidate, language):
    original = normalized_utterance(source)
    if original == normalized_utterance(candidate):
        return False
    if not DELIMITED_LITERAL.fullmatch(source.strip()) and any(
        match.lastindex <= 3 and normalized_utterance(match.group(match.lastindex)) == original
        for match in DELIMITED_LITERAL.finditer(candidate)
    ):
        return False

    if language == "Korean":
        candidate_prose = DELIMITED_LITERAL.sub(" ", candidate)
        sentences = re.split(r"(?<=[가-힣][.!?])\s+", candidate_prose.strip())
        return all(REPORTED_KOREAN_ENDING.search(normalized_utterance(sentence)) for sentence in sentences)
    if language == "English":
        return bool(REPORTED_ENGLISH.match(candidate))
    return True


def structured_literals(text):
    for match in STRUCTURED_LITERAL.findall(ORDERED_LIST_MARKER.sub("", text)):
        value = match.rstrip(".,;!")
        yield PATH_PARTICLE.sub("", value) if "/" in value else value


def quoted_literals(text):
    return (match.group(match.lastindex) for match in DELIMITED_LITERAL.finditer(text))


def preserves_literals(original, candidate):
    if set(structured_literals(original)) != set(structured_literals(candidate)):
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

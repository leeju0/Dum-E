import re

SUMMARY_CANCELLED = "SUMMARY_CANCELLED"
CONVERSATION_TIME_PREFIX = re.compile(r"\A\[Conversation time: [^\]\r\n]+\]\r?\n")
KOREAN_PROSE = re.compile(r"[가-힣]")
USER_NAME_QUERY = re.compile(
    r"(?<!\w)(?:나의|내|저의|제)\s*이름(?:은|이|을)?\s*(?:뭐|무엇|기억나|기억하(?:니|나요)|[?？]|$)"
    r"|\b(?:what(?:['’]s| is)|do you remember) my name\b",
    re.IGNORECASE,
)
UNPAIRED_SURROGATE = re.compile(r"[\ud800-\udfff]")


class WorkerError(Exception):
    pass

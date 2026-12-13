import re

SUMMARY_CANCELLED = "SUMMARY_CANCELLED"
CONVERSATION_TIME_PREFIX = re.compile(r"\A\[Conversation time: [^\]\r\n]+\]\r?\n")
UNPAIRED_SURROGATE = re.compile(r"[\ud800-\udfff]")


class WorkerError(Exception):
    pass

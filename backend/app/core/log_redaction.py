import logging
import re
import sys

_SECRET = re.compile(r"(AIza[\w-]{10,}|AQ\.[\w-]{10,}|sk-[\w-]{10,}|(?i:bearer|key=)\s*[\w.-]{10,})")


class RedactKeys(logging.Formatter):
    """Last line of defence: keys are never logged on purpose, and are scrubbed if one slips through."""

    def format(self, record: logging.LogRecord) -> str:
        return _SECRET.sub("[key]", super().format(record))


def setup_logging() -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(RedactKeys("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    for noisy in ("httpx", "httpcore", "websockets"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

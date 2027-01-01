import json
import logging


class SafeFormatter(logging.Formatter):
    """Allowlist metadata. Never serialize request bodies, URLs or exception messages."""
    def format(self, record):
        return json.dumps({"time": self.formatTime(record), "level": record.levelname,
                           "logger": record.name, "event": getattr(record, "event", "application"),
                           "status": getattr(record, "status_code", None),
                           "exception": record.exc_info[0].__name__ if record.exc_info and record.exc_info[0] else None})

"""Keep access logs useful without recording signed workflow links or personal form values."""

from logging import Filter
import re


class AccessLogFilter(Filter):
    def filter(self, record):
        # Django's development server supplies the request line as its first argument.
        if (
            isinstance(record.args, tuple)
            and record.args
            and isinstance(record.args[0], str)
        ):
            line = re.sub(r"(\S+)\?\S+(?= HTTP/)", r"\1", record.args[0])
            record.args = (line, *record.args[1:])
        return True

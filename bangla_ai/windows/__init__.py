"""The Windows version: a tray app that turns Banglish into Bangla in any window."""

import logging
import sys
import traceback
from pathlib import Path


def log_failure(what):
    """Log the exception being handled, but not its message: that could contain typed text."""
    kind, _, trace = sys.exc_info()
    calls = [f"{Path(frame.f_code.co_filename).name}:{line}" for frame, line in traceback.walk_tb(trace)]
    logging.getLogger(__name__).error("%s failed: %s (%s)", what, kind.__name__, " > ".join(calls))

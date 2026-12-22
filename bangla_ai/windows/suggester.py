"""The Claude layer as the Windows app uses it."""

from ..claude import Suggester

# Models that think before they answer but accept being told not to. (The newer Opus and
# Sonnet models reject the setting.)
THINKING_OPTIONAL = {"claude-haiku-5-5"}


class WindowsSuggester(Suggester):
    """Hands results to `post` and knows one more status: "no-credit"."""

    def __init__(self, config, post, thinking=True):
        """post(fn) must run fn later on the thread that owns the typing (InputThread.post)."""
        super().__init__(config)
        self._post = post
        self._thinking = thinking

    def key_changed(self):
        """The user saved or removed the API key: forget everything tied to the old one."""
        with self._lock:
            self._client = None
        self._backoff_until = 0.0
        self.status = None

    def _call_back(self, callback, result):
        self._post(lambda: callback(result))

    def _params(self, context, roman):
        params = super()._params(context, roman)
        if not self._thinking and params["model"] in THINKING_OPTIONAL:
            params["thinking"] = {"type": "disabled"}
        return params

    def _error_status(self, error):
        if "credit balance is too low" in str(error):
            return 60, "no-credit"
        return super()._error_status(error)

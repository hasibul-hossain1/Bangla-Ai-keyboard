"""What the Windows version changes about the Claude requests. Fake HTTP: no network, no cost."""

import json
import queue
import sys
import time
import unittest

try:
    import anthropic
    import httpx2

    from bangla_ai.config import DEFAULTS
except ImportError as e:  # anthropic is only in the app's venv
    SKIP_REASON = f"needs the app's dependencies: {e}"
else:
    SKIP_REASON = None if sys.platform == "win32" else "Windows only"

LOW_CREDIT = "Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits."


def _answer(words=("আমি",), completion=""):
    text = json.dumps({"words": list(words), "completion": completion}, ensure_ascii=False)
    return httpx2.Response(200, json={
        "id": "msg_test", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
        "content": [{"type": "text", "text": text}], "stop_reason": "end_turn", "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    })


def _bad_request(message):
    return httpx2.Response(400, json={"type": "error", "error": {"type": "invalid_request_error", "message": message}})


@unittest.skipIf(SKIP_REASON, SKIP_REASON)
class WindowsSuggesterTest(unittest.TestCase):
    def make(self, handler, thinking=True, **overrides):
        from bangla_ai.windows.suggester import WindowsSuggester

        self.requests = []
        self.posted = queue.SimpleQueue()

        def recording_handler(request):
            self.requests.append(json.loads(request.content))
            return handler(request)

        suggester = WindowsSuggester(dict(DEFAULTS, **overrides), self.posted.put, thinking=thinking)
        self.client = anthropic.Anthropic(
            api_key="test-key", max_retries=0,
            http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(recording_handler)),
        )
        suggester._client = self.client
        self.addCleanup(suggester.shutdown)
        return suggester

    def test_thinking_can_be_turned_off_for_haiku(self):
        s = self.make(lambda r: _answer(), thinking=False)
        s._fetch("", "ami")
        self.assertEqual(self.requests[0]["thinking"], {"type": "disabled"})
        self.assertEqual(self.requests[0]["output_config"]["effort"], "low")

    def test_request_is_the_shared_one_when_thinking_stays_on(self):
        s = self.make(lambda r: _answer(), thinking=True)
        s._fetch("", "ami")
        self.assertNotIn("thinking", self.requests[0])

    def test_other_models_reject_the_setting_so_it_is_not_sent(self):
        s = self.make(lambda r: _answer(), thinking=False, model="claude-opus-5-5")
        s._fetch("", "ami")
        self.assertNotIn("thinking", self.requests[0])

    def test_result_is_handed_to_post_not_called_from_the_worker(self):
        s = self.make(lambda r: _answer(["আমি"]))
        results = []
        self.assertTrue(s.request("", "ami", results.append))
        call = self.posted.get(timeout=5)
        self.assertEqual(results, [])
        call()
        self.assertEqual(results[0].words, ["আমি"])

    def test_empty_account_has_its_own_status(self):
        s = self.make(lambda r: _bad_request(LOW_CREDIT))
        self.assertIsNone(s._fetch("", "ami"))
        self.assertEqual(s.status, "no-credit")
        self.assertGreater(s._backoff_until, time.monotonic() + 55)

    def test_other_bad_requests_stay_plain_errors(self):
        s = self.make(lambda r: _bad_request("messages: at least one message is required"))
        self.assertIsNone(s._fetch("", "ami"))
        self.assertEqual(s.status, "error")

    def test_new_key_is_used_at_once(self):
        s = self.make(lambda r: _bad_request(LOW_CREDIT))
        s._fetch("", "ami")
        self.assertFalse(s.request("", "ami", lambda result: None))  # still backing off
        s.key_changed()
        self.assertIsNone(s.status)
        self.assertIsNone(s._client)  # built again with the new key on the next request
        s._client = self.client
        self.assertTrue(s.request("", "ami", lambda result: None))


if __name__ == "__main__":
    unittest.main()

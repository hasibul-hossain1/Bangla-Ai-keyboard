"""Measure how fast Claude answers while typing, and how often its first word is right.

Sends 30 Banglish words twice, with Claude's "thinking" on and off, using the saved API key
and the settings the app uses. This makes 61 real requests, which cost a few cents at most
with the default model.

    .venv\\Scripts\\python tools\\claude_speed_test.py
"""

import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import anthropic

from bangla_ai import claude, keystore
from bangla_ai.config import load_config
from bangla_ai.windows.suggester import WindowsSuggester

# (text before the cursor, what is typed, right answers)
WORDS = [
    ("", "ami", "আমি"),
    ("আমি ", "bhalo", "ভালো ভাল"),
    ("আমি ভালো ", "achi", "আছি"),
    ("তুমি ", "kemon", "কেমন"),
    ("তুমি কেমন ", "acho", "আছো আছ"),
    ("", "dhonnobad", "ধন্যবাদ"),
    ("কাল আমার ", "porikkha", "পরীক্ষা"),
    ("", "hello", "হ্যালো"),
    ("আমার ", "phone", "ফোন"),
    ("আমার ফোনে ", "charge", "চার্জ"),
    ("একটা ", "email", "ইমেইল ই-মেইল ইমেল"),
    ("আজ অফিসে ", "meeting", "মিটিং"),
    ("আমার ", "computer", "কম্পিউটার"),
    ("আমি বাজারে ", "jabo", "যাবো যাব"),
    ("সে ভাত ", "khacche", "খাচ্ছে"),
    ("আপনার নাম ", "ki", "কি কী"),
    ("আপনি ", "kothay", "কোথায়"),
    ("আমাদের দেশের নাম ", "bangladesh", "বাংলাদেশ"),
    ("মেয়েটির ", "shami", "স্বামী"),
    ("তিনি একজন ", "shikkhok", "শিক্ষক"),
    ("ঢাকা ", "bishwobiddaloy", "বিশ্ববিদ্যালয়"),
    ("আমি তোমাকে ", "bhalobashi", "ভালোবাসি ভালবাসি"),
    ("একটা কাঠের ", "table", "টেবিল"),
    ("আমার মাথা ", "betha", "ব্যথা ব্যাথা"),
    ("বাইরে বৃষ্টি ", "hocche", "হচ্ছে"),
    ("দয়া করে একটু ", "opekkha", "অপেক্ষা"),
    ("শুভ ", "jonmodin", "জন্মদিন"),
    ("গাড়িটা খুব ", "druto", "দ্রুত"),
    ("রাস্তায় অনেক ", "jam", "জ্যাম"),
    ("এক গ্লাস ", "pani", "পানি"),
]

# Dollars per million input and output tokens.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-5": (4.0, 20.0)}


def ask(client, suggester, context, roman):
    """(seconds, first word, has a continuation, input tokens, output tokens)"""
    params = suggester._params(context, roman)
    started = time.perf_counter()
    response = client.messages.create(**params)
    seconds = time.perf_counter() - started
    text = next((block.text for block in response.content if block.type == "text"), "")
    try:
        result = claude._clean(json.loads(text), 4)
    except ValueError:
        result = None
    word = result.words[0] if result and result.words else ""
    return seconds, word, bool(result and result.completion), response.usage.input_tokens, response.usage.output_tokens


def main():
    config = load_config()
    key = keystore.load_api_key()
    if not key:
        print("API key set kora nei. Age eta chalan:  .venv\\Scripts\\python -m bangla_ai --set-key")
        return 1
    client = anthropic.Anthropic(api_key=key, max_retries=0, timeout=20)
    modes = {
        name: WindowsSuggester(config, post=None, thinking=thinking)
        for name, thinking in (("thinking on ", True), ("thinking off", False))
    }
    results = {name: [] for name in modes}
    print(f"Model: {config['model']}, {len(WORDS)} ta word, duibhabe ...")
    try:
        # The first request also opens the connection, so it is not counted.
        ask(client, modes["thinking off"], "", "ami")
        with ThreadPoolExecutor(2) as pool:
            for context, roman, _ in WORDS:
                # Both ways at the same moment, so a slow spell on the network hits both.
                jobs = {name: pool.submit(ask, client, s, context, roman) for name, s in modes.items()}
                for name, job in jobs.items():
                    results[name].append(job.result())
    except anthropic.AuthenticationError:
        print("API key ta Claude nicche na. --set-key diye abar set korun.")
        return 1
    except anthropic.APIStatusError as e:
        if "credit balance is too low" in str(e):
            print("Account e API credit nei: platform.claude.com er Billing page dekhun.")
        else:
            print(f"Claude API error {e.status_code}.")
        return 1
    except anthropic.APIConnectionError:
        print("Claude API te connect kora gelo na.")
        return 1
    finally:
        for suggester in modes.values():
            suggester.shutdown()

    price_in, price_out = PRICES.get(config["model"], (0, 0))
    total = 0.0
    for name, rows in results.items():
        seconds = sorted(row[0] for row in rows)
        right = [row[1] in answers.split() for row, (_, _, answers) in zip(rows, WORDS)]
        tokens_in, tokens_out = sum(row[3] for row in rows), sum(row[4] for row in rows)
        cost = (tokens_in * price_in + tokens_out * price_out) / 1e6
        total += cost
        print(
            f"{name}: moddhom {statistics.median(seconds):.2f} s, dhire 10% {seconds[int(len(seconds) * 0.9)]:.2f} s, "
            f"thik word {sum(right)}/{len(right)}, porer kotha {sum(row[2] for row in rows)}/{len(rows)}, "
            f"token {tokens_in / len(rows):.0f} in / {tokens_out / len(rows):.0f} out, "
            f"1000 suggestion ${cost / len(rows) * 1000:.2f}"
        )
        missed = [f"{roman}={row[1] or '-'}" for row, (_, roman, _), ok in zip(rows, WORDS, right) if not ok]
        if missed:
            print("    mele ni:", ", ".join(missed))
    print(f"Mot khoroch: ${total:.3f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

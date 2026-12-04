"""One cheap Claude API call to confirm credentials work (costs a fraction of a cent).

Credentials: `ant auth login`, or ANTHROPIC_API_KEY in .env (see .env.example).
"""

from __future__ import annotations

import time

import anthropic
from dotenv import load_dotenv

MODEL = "claude-haiku-5-5"


def main() -> None:
    load_dotenv()  # picks up ANTHROPIC_API_KEY from .env if present
    client = anthropic.Anthropic()

    start = time.perf_counter()
    try:
        response = client.messages.create(
            model=MODEL,
            max_tokens=256,
            output_config={"effort": "low"},
            messages=[{"role": "user", "content": "Reply with exactly: API OK"}],
        )
    except anthropic.AuthenticationError:
        raise SystemExit("Authentication failed: run `ant auth login` or set ANTHROPIC_API_KEY in .env.")
    except anthropic.APIConnectionError as e:
        raise SystemExit(f"Could not reach the API: {e}")
    latency_ms = (time.perf_counter() - start) * 1000

    text = "".join(b.text for b in response.content if b.type == "text")
    print(f"Model:       {response.model}")
    print(f"Stop reason: {response.stop_reason}")
    print(f"Reply:       {text.strip()}")
    print(f"Tokens:      {response.usage.input_tokens} in / {response.usage.output_tokens} out")
    print(f"Latency:     {latency_ms:.0f} ms")


if __name__ == "__main__":
    main()

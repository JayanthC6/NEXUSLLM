"""Manual native streaming smoke test using the actual OpenAI SDK."""
import argparse
import os
from getpass import getpass
from pathlib import Path
import sys

from dotenv import dotenv_values
import httpx2
from openai import OpenAI, APIError


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", choices=["nexus-auto", "nexus-gemini", "nexus-groq"], default="nexus-auto")
    root = Path(__file__).resolve().parents[2]
    port = os.environ.get("NEXUS_WEB_PORT") or dotenv_values(root / ".env").get("NEXUS_WEB_PORT") or "5174"
    parser.add_argument("--base-url", default=f"http://localhost:{port}/gateway/v1")
    args = parser.parse_args()
    key = getpass("NexusLLM tenant API key: ").strip()
    if not key.startswith("nxl_") or len(key) != 47:
        raise SystemExit("A valid NexusLLM tenant key is required.")
    finished = None
    usage = None
    actual_model = None
    print("\nStreaming response:")
    try:
        with OpenAI(base_url=args.base_url, api_key=key, max_retries=0, timeout=75,
                    http_client=httpx2.Client(trust_env=False, timeout=75)) as client:
            with client.chat.completions.create(
                model=args.model, messages=[{"role": "user", "content": "Explain binary search in three short paragraphs."}],
                max_completion_tokens=512, stream=True, stream_options={"include_usage": True},
            ) as stream:
                for chunk in stream:
                    actual_model = chunk.model
                    if chunk.usage is not None:
                        usage = chunk.usage
                    for choice in chunk.choices:
                        if choice.delta.content:
                            print(choice.delta.content, end="", flush=True)
                        if choice.finish_reason:
                            finished = choice.finish_reason
    except KeyboardInterrupt:
        raise SystemExit("\nCancelled locally. Partial output is incomplete.") from None
    except APIError as exc:
        sys.exit(f"\nStreaming failed ({type(exc).__name__}); inspect gateway logs.")
    print()
    if finished is None:
        raise SystemExit("Incomplete stream: no finish reason received.")
    print("Actual model:", actual_model)
    print("Finish reason:", finished)
    print("Reported usage:", usage)


if __name__ == "__main__":
    main()

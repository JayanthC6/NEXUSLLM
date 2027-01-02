import os
from pathlib import Path
from getpass import getpass

import httpx2
from dotenv import dotenv_values
from openai import OpenAI, APIStatusError


def main():
    root = Path(__file__).resolve().parents[2]
    config = dotenv_values(root / ".env")

    port = os.getenv("NEXUS_WEB_PORT") or config.get(
        "NEXUS_WEB_PORT"
    ) or "5174"

    base_url = f"http://localhost:{int(port)}/gateway/v1"

    key = getpass("NexusLLM tenant API key: ").strip()

    if not key.startswith("nxl_") or len(key) != 47:
        raise SystemExit(
            "A valid NexusLLM tenant key is required."
        )

    with OpenAI(
        base_url=base_url,
        api_key=key,
        max_retries=0,
        timeout=45,
        http_client=httpx2.Client(
            trust_env=False,
            timeout=45
        ),
    ) as client:

        try:
            models = client.models.list()

            print(
                "Available model aliases:",
                ", ".join(model.id for model in models.data)
            )

            raw = client.chat.completions.with_raw_response.create(
                model="nexus-auto",
                messages=[
                    {
                        "role": "system",
                        "content": "Answer in one short sentence."
                    },
                    {
                        "role": "user",
                        "content": "Explain binary search."
                    },
                ],
                max_completion_tokens=512,
            )

            completion = raw.parse()

        except APIStatusError as error:
            raise SystemExit(
                f"Gateway returned HTTP {error.status_code}; "
                "check quota, key and gateway logs."
            ) from None

        print("Provider:", raw.headers.get("x-nexus-provider"))
        print("Fallback:", raw.headers.get("x-nexus-fallback"))
        print("Actual model:", completion.model)
        print("Finish reason:", completion.choices[0].finish_reason)
        print("Response:", completion.choices[0].message.content)
        print("Reported usage:", completion.usage)


if __name__ == "__main__":
    main()
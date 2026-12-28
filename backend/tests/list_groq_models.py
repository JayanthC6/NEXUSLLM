import httpx

from app.core.config import settings


url = "https://api.groq.com/openai/v1/models"

headers = {
    "Authorization": (
        f"Bearer {settings.GROQ_API_KEY.get_secret_value()}"
    )
}

response = httpx.get(
    url,
    headers=headers,
    timeout=30
)

if response.status_code == 200:

    data = response.json()

    print("\nAvailable Groq Models:\n")

    for model in data.get("data", []):
        print(model["id"])

else:
    print("Status Code:", response.status_code)
    print("Provider Error:", response.text)
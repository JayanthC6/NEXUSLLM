import httpx

from app.core.config import settings


url = "https://generativelanguage.googleapis.com/v1beta/models"

headers = {
    "x-goog-api-key": settings.GEMINI_API_KEY.get_secret_value()
}

response = httpx.get(
    url,
    headers=headers,
    timeout=30
)

if response.status_code == 200:

    data = response.json()

    print("\nAvailable Gemini Models:\n")

    for model in data.get("models", []):

        methods = model.get(
            "supportedGenerationMethods", []
        )

        if "generateContent" in methods:
            print(model["name"])

    if data.get("nextPageToken"):
        print("\nAdditional models available on next page.")

else:
    print("Status Code:", response.status_code)
    print("Error:", response.text)
import os

from decimal import Decimal, InvalidOperation
from dotenv import load_dotenv


load_dotenv()


def read_price(name: str) -> Decimal | None:

    value = os.getenv(name)

    if not value:
        return None

    try:

        price = Decimal(value)

        if not price.is_finite() or price < 0:
            return None

        return price

    except InvalidOperation:

        return None


MODEL_PRICING = {

    ("gemini", "gemini-3.1-flash-lite"): {
        "input": read_price("GEMINI_INPUT_PRICE"),
        "output": read_price("GEMINI_OUTPUT_PRICE")
    },

    ("groq", "openai/gpt-oss-20b"): {
        "input": read_price("GROQ_INPUT_PRICE"),
        "output": read_price("GROQ_OUTPUT_PRICE")
    }

}
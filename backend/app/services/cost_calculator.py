from decimal import Decimal, ROUND_HALF_UP

from app.core.pricing import MODEL_PRICING
from app.schemas.chat import ChatResponse


class CostCalculator:

    TOKENS_PER_MILLION = Decimal("1000000")

    PRECISION = Decimal("0.0000000001")

    def calculate(
        self,
        response: ChatResponse
    ) -> Decimal | None:

        # Cached requests do not invoke an LLM
        if response.cache_hit:

            return Decimal("0.0000000000")

        # Identify provider and model
        model_key = (
            response.provider,
            response.model
        )

        pricing = MODEL_PRICING.get(model_key)

        # Unknown model pricing
        if pricing is None:

            return None

        input_price = pricing.get("input")
        output_price = pricing.get("output")

        # Missing pricing information
        if input_price is None or output_price is None:

            return None

        # Missing token usage
        if (
            response.input_tokens is None
            or response.output_tokens is None
        ):

            return None

        if (
            response.input_tokens < 0
            or response.output_tokens < 0
        ):

            return None

        input_tokens = Decimal(response.input_tokens)

        output_tokens = Decimal(response.output_tokens)

        # Calculate individual costs
        input_cost = (
            input_tokens * input_price
        ) / self.TOKENS_PER_MILLION

        output_cost = (
            output_tokens * output_price
        ) / self.TOKENS_PER_MILLION

        total_cost = input_cost + output_cost

        return total_cost.quantize(
            self.PRECISION,
            rounding=ROUND_HALF_UP
        )


cost_calculator = CostCalculator()
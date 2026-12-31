class AllProvidersFailedError(Exception):

    def __init__(self, attempted_providers: list[str]):

        self.attempted_providers = attempted_providers

        super().__init__(
            "All attempted LLM providers failed"
        )


class InvalidProviderResponseError(ValueError):
    """An upstream provider returned malformed or unusable response data."""


class ProviderContentRejectedError(ValueError):
    """An explicit provider content/filter rejection; do not fail over."""

class AllProvidersFailedError(Exception):

    def __init__(self, attempted_providers: list[str]):

        self.attempted_providers = attempted_providers

        super().__init__(
            "All attempted LLM providers failed"
        )
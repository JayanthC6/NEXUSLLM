from abc import ABC, abstractmethod

from app.schemas.chat import ChatRequest, ChatResponse


class BaseProvider(ABC):

    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    async def generate(
        self, request: ChatRequest
    ) -> ChatResponse:
        pass
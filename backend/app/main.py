from fastapi import FastAPI

from app.api.chat import router as chat_router


app = FastAPI(
    title="NexusLLM",
    description="Intelligent LLM Gateway with Smart Fallbacks",
    version="0.1.0"
)


app.include_router(chat_router)


@app.get("/")
async def root():

    return {
        "service": "NexusLLM",
        "version": "0.1.0",
        "message": "LLM Gateway is running"
    }


@app.get("/health")
async def health_check():

    return {
        "status": "healthy"
    }
from fastapi import FastAPI

from app.api.health import router as health_router
from app.api.reviews import router as reviews_router
from app.api.chat import router as chat_router
from app.api.workflows import router as workflows_router

app = FastAPI(title="Nexora Enterprise API", version="0.1.0")
app.include_router(health_router)
app.include_router(chat_router)
app.include_router(reviews_router)
app.include_router(workflows_router)


@app.get("/", tags=["Overview"])
def application_info() -> dict[str, str]:
    return {"name": app.title, "version": app.version, "docs": app.docs_url}

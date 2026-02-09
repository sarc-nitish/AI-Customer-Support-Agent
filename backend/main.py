from fastapi import FastAPI

from backend.chat_router import router as chat_router
from backend.database.init_db import init_db

app = FastAPI(title="Customer Support Agent")
app.include_router(chat_router)


@app.on_event("startup")
def startup() -> None:
    init_db()


@app.get("/")
def root() -> dict:
    return {"status": "ok"}

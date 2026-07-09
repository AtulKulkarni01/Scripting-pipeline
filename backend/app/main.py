"""FastAPI app entrypoint.  Run:  uvicorn backend.app.main:app --reload"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .db import Base, engine
from .routes import router

app = FastAPI(title="Class Script Authoring Pipeline")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],   # Vite dev server
    allow_methods=["*"],
    allow_headers=["*"],
)

Base.metadata.create_all(engine)
app.include_router(router)


@app.get("/health")
def health():
    return {"ok": True}

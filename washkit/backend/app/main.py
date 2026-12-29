from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .clock import resolve_now
from .routes import router

app = FastAPI(title="WashKit", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)


@app.get("/health")
def health(request: Request):
    return {"status": "ok", "service": "washkit", "now": resolve_now(request).isoformat()}

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from .clock import resolve_now
from .routes import router
from .routes_cards import router as cards_router
from .routes_staff import router as staff_router

app = FastAPI(title="WashKit", version="1.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(router)
app.include_router(cards_router)
app.include_router(staff_router)


@app.get("/health")
def health(request: Request):
    return {"status": "ok", "service": "washkit", "now": resolve_now(request).isoformat()}

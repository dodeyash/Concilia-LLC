from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from core_api.draft.router import router as draft_router

app = FastAPI(
    title="Expense Splitting Draft API",
    version="0.2.0",
    description="Draft expense creation and exact allocation mechanics.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(draft_router)

from fastapi import APIRouter

from hypergolic.sessions.routes import (
    context,
    lifecycle,
    listing,
    review_questions,
    transcript,
    watches,
)

router = APIRouter()
for sub in (listing, lifecycle, transcript, context, review_questions, watches):
    router.include_router(sub.router, prefix="/api/sessions", tags=["sessions"])

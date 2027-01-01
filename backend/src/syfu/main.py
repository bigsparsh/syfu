import asyncio
from contextlib import asynccontextmanager, suppress
from syfu import automation, memory, jobs, maintenance
from background.protection import Conflict

import uvicorn
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from fastapi import FastAPI

from syfu.api.routers.api import api_router
from syfu.tools import workspace, attachments
from syfu.core.db import init_db


async def google_schedule():
    import logging
    from syfu.google_sync import due_sync
    while True:
        try:
            await asyncio.to_thread(due_sync)
        except Exception:
            logging.warning("Google sync interrupted. Retrying next minute.")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    memory.initialize()
    workers = [asyncio.create_task(maintenance.schedule(lane)) for lane in maintenance.INTERVAL]
    from syfu import google_auth
    google_job = asyncio.create_task(google_schedule()) if google_auth.active else None
    try:
        yield
    finally:
        if google_job:
            google_job.cancel()
            with suppress(asyncio.CancelledError):
                await google_job
        for job in workers:
            job.cancel()
        await asyncio.gather(*workers, return_exceptions=True)


app = FastAPI(lifespan=lifespan)

app.include_router(api_router)
app.include_router(maintenance.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(attachments.router, prefix="/api")
app.include_router(workspace.router, prefix="/api")
app.include_router(automation.router, prefix="/api")
app.include_router(memory.router, prefix="/api")


@app.exception_handler(Conflict)
async def memory_conflict(request, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.exception_handler(StaleDataError)
async def missing_record(request, exc):
    return JSONResponse({"detail": "Record not found"}, status_code=404)


@app.exception_handler(IntegrityError)
async def invalid_record(request, exc):
    return JSONResponse({"detail": "Invalid reference or conflicting record"}, status_code=409)


if __name__ == "__main__":
    uvicorn.run("syfu.main:app", host="127.0.0.1", port=8000)

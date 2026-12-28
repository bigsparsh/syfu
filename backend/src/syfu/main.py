import asyncio
from contextlib import asynccontextmanager, suppress
from syfu import automation, memory

import uvicorn
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from fastapi import FastAPI

from syfu.api.routers.api import api_router
from syfu.core.db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    memory.initialize()
    job = asyncio.create_task(memory.schedule())
    try:
        yield
    finally:
        job.cancel()
        with suppress(asyncio.CancelledError):
            await job


app = FastAPI(lifespan=lifespan)

app.include_router(api_router)
app.include_router(automation.router, prefix="/api")
app.include_router(memory.router, prefix="/api")


@app.exception_handler(StaleDataError)
async def missing_record(request, exc):
    return JSONResponse({"detail": "Record not found"}, status_code=404)


@app.exception_handler(IntegrityError)
async def invalid_record(request, exc):
    return JSONResponse({"detail": "Invalid reference or conflicting record"}, status_code=409)


if __name__ == "__main__":
    uvicorn.run("syfu.main:app", host="127.0.0.1", port=8000)

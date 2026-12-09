"""Точка входу FastAPI."""
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import errors as pgerrors

from . import config, z2m
from .routers import admin, public

config.ensure_dirs()


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(z2m.run_forever())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


app = FastAPI(title="Monitor Production", lifespan=lifespan)

app.include_router(public.router)
app.include_router(admin.router)


@app.get("/api/health")
def health():
    return {"status": "ok"}


# Порушення обмежень БД перетворюємо на 409/422 з українським текстом, а не на 500.
@app.exception_handler(pgerrors.UniqueViolation)
async def _unique_violation(request: Request, exc: pgerrors.UniqueViolation):
    return JSONResponse(status_code=409, content={"detail": "Значення вже існує (порушення унікальності)"})


@app.exception_handler(pgerrors.CheckViolation)
async def _check_violation(request: Request, exc: pgerrors.CheckViolation):
    return JSONResponse(status_code=422, content={"detail": "Значення не задовольняє обмеження бази даних"})


@app.exception_handler(pgerrors.ForeignKeyViolation)
async def _fk_violation(request: Request, exc: pgerrors.ForeignKeyViolation):
    return JSONResponse(status_code=409, content={"detail": "Значення посилається на неіснуючий запис"})


@app.exception_handler(pgerrors.NotNullViolation)
async def _notnull_violation(request: Request, exc: pgerrors.NotNullViolation):
    return JSONResponse(status_code=422, content={"detail": "Обов'язкове поле не заповнене"})

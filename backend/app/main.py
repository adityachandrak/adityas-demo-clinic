"""Clinic API: FastAPI on AWS Lambda behind CloudFront."""

import json

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from mangum import Mangum
from starlette.exceptions import HTTPException

import account_settings
import accounts
import appointments
import assistant
import automation
import db
import finance
import medicine
import patients
import payments
import people
import public
import reports
import roles
import stock
from limits import fair_use
from schemas import Health

CODES = {400: "invalid", 401: "unauthenticated", 403: "forbidden", 404: "not_found", 405: "not_allowed",
         409: "conflict", 429: "too_many", 503: "unavailable"}

# The contract is published in docs/openapi.yaml; the live API does not describe itself.
app = FastAPI(title="Aditya's Demo Clinic API", openapi_url=None, dependencies=[Depends(fair_use)])


def problem(status: int, message: str) -> JSONResponse:
    return JSONResponse({"code": CODES.get(status, "error"), "message": message}, status)


@app.exception_handler(HTTPException)
def http_error(_: Request, error: HTTPException):
    return problem(error.status_code, str(error.detail))


@app.exception_handler(RequestValidationError)
def invalid(_: Request, error: RequestValidationError):
    first = error.errors()[0]
    where = ".".join(str(part) for part in first["loc"][1:])
    return problem(400, f"{where}: {first['msg']}".removeprefix(": ")[:500])


@app.exception_handler(db.Conflict)
def conflict(_: Request, error: db.Conflict):
    return problem(409, "Someone else just changed this. Refresh and try again.")


@app.middleware("http")
async def guard(request: Request, call_next):
    try:
        response = await call_next(request)
    except Exception as error:
        # The reason goes to the log, never to the visitor.
        print(json.dumps({"level": "error", "path": request.url.path, "error": repr(error)[:1000]}))
        response = problem(500, "Something went wrong on our side.")
    response.headers["cache-control"] = "no-store"
    return response


@app.get("/api/health", response_model=Health)
def health():
    try:
        db.get("HEALTH", "HEALTH")
    except Exception as error:
        print(json.dumps({"level": "error", "check": "database", "error": repr(error)[:1000]}))
        return JSONResponse({"status": "unhealthy", "database": "unreachable"}, 503)
    return {"status": "healthy", "database": "ok"}


for module in (public, accounts, account_settings, roles, appointments, patients, reports, finance, payments, medicine, stock,
               people, assistant, automation):
    app.include_router(module.router, prefix="/api")

handler = Mangum(app, lifespan="off")

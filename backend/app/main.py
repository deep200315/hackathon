from contextlib import asynccontextmanager
from typing import AsyncIterator, List

from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.chief_service import ChiefService, get_service
from app.config import get_settings
from app.errors import BadRequest, NotFound
from app.renewal_service import RenewalService, get_renewal_service
from app.schemas import (AskRequest, AskResponse, EvalsResponse, ExplainResponse, ForgetRequest,
                         ForgetResponse, HealthResponse, LedgerStatus, MemorySnapshot, RenewalAnswer,
                         RenewalAskRequest, RenewalAskResponse, RenewalCase, RenewalTimeline, ResetRequest,
                         ResetResponse, Rider, TimelineResponse, TurnsResponse)

VERSION = "0.1.0"



@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Build the 1000 and 10000 stores and their base memories in the background, so the first ask is fast."""
    get_service().start_preload()
    yield


app = FastAPI(title="Chief console API", version=VERSION, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_settings().CORS_ORIGINS,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.exception_handler(BadRequest)
def bad_request(_: Request, error: BadRequest) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=400)


@app.exception_handler(NotFound)
def not_found(_: Request, error: NotFound) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=404)


@app.get("/health", response_model=HealthResponse)
def health(service: ChiefService = Depends(get_service),
           renewal: RenewalService = Depends(get_renewal_service)) -> HealthResponse:
    return HealthResponse(version=VERSION, sizes=service.sizes(), model=service.model_info(),
                          turn_log=service.turn_log_enabled(), renewal_sizes=renewal.sizes())


@app.get("/api/riders", response_model=List[Rider])
def riders(size: str, service: ChiefService = Depends(get_service)) -> List[Rider]:
    return service.riders(size)


@app.post("/api/ask", response_model=AskResponse)
def ask(body: AskRequest, service: ChiefService = Depends(get_service)) -> AskResponse:
    return service.ask(body)


@app.get("/api/memory", response_model=MemorySnapshot)
def memory(session_id: str, size: str, login: str, at: str = "09:05",
           service: ChiefService = Depends(get_service)) -> MemorySnapshot:
    return service.memory(session_id, size, login, at)


@app.get("/api/ledger/verify", response_model=LedgerStatus)
def ledger_verify(session_id: str, size: str, service: ChiefService = Depends(get_service)) -> LedgerStatus:
    return service.ledger_verify(session_id, size)


@app.get("/api/turns", response_model=TurnsResponse)
def turns(session_id: str, service: ChiefService = Depends(get_service)) -> TurnsResponse:
    return TurnsResponse(enabled=service.turn_log_enabled(), turns=service.turns(session_id))


@app.post("/api/forget", response_model=ForgetResponse)
def forget(body: ForgetRequest, service: ChiefService = Depends(get_service)) -> ForgetResponse:
    return service.forget(body)


@app.post("/api/session/reset", response_model=ResetResponse)
def reset(body: ResetRequest, service: ChiefService = Depends(get_service)) -> ResetResponse:
    service.reset(body.session_id)
    return ResetResponse(reset=True)


@app.get("/api/timeline", response_model=TimelineResponse)
def timeline(size: str, login: str, from_: str = Query("08:40", alias="from"), to: str = "09:05",
             service: ChiefService = Depends(get_service)) -> TimelineResponse:
    return TimelineResponse(cells=service.timeline(size, login, from_, to))


@app.get("/api/explain/{question_id}", response_model=ExplainResponse)
def explain(question_id: str, size: str, service: ChiefService = Depends(get_service)) -> ExplainResponse:
    return service.explain(question_id, size)


@app.get("/api/evals", response_model=EvalsResponse)
def evals(service: ChiefService = Depends(get_service)) -> EvalsResponse:
    return service.evals()


# ---- Renewal ("Leena's desk") --------------------------------------------------------------------

@app.get("/api/renewal/cases", response_model=List[RenewalCase])
def renewal_cases(size: str, renewal: RenewalService = Depends(get_renewal_service)) -> List[RenewalCase]:
    return renewal.cases(size)


@app.get("/api/renewal/answer", response_model=RenewalAnswer)
def renewal_answer(size: str, task: str, viewer: str, at: str,
                   renewal: RenewalService = Depends(get_renewal_service)) -> RenewalAnswer:
    return renewal.answer(size, task, viewer, at)


@app.get("/api/renewal/timeline", response_model=RenewalTimeline)
def renewal_timeline(size: str, task: str, viewer: str, from_: str = Query("15:00", alias="from"), to: str = "17:30",
                     renewal: RenewalService = Depends(get_renewal_service)) -> RenewalTimeline:
    return RenewalTimeline(cells=renewal.timeline(size, task, viewer, from_, to))


@app.get("/api/renewal/explain/{question_id}", response_model=ExplainResponse)
def renewal_explain(question_id: str, size: str,
                    renewal: RenewalService = Depends(get_renewal_service)) -> ExplainResponse:
    return renewal.explain(question_id, size)


@app.post("/api/renewal/ask", response_model=RenewalAskResponse)
def renewal_ask(body: RenewalAskRequest, renewal: RenewalService = Depends(get_renewal_service)) -> RenewalAskResponse:
    return renewal.ask(body)


@app.post("/api/renewal/session/reset", response_model=ResetResponse)
def renewal_reset(body: ResetRequest, renewal: RenewalService = Depends(get_renewal_service)) -> ResetResponse:
    renewal.reset(body.session_id)
    return ResetResponse(reset=True)

import json
import logging
import queue
import threading

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ..errors import ApiError
from ..models import AskRequest
from ..services import assistant, texts, translator

router = APIRouter(tags=["ask"])
log = logging.getLogger("uvicorn.error")


@router.post("/ask")
def ask(req: AskRequest):
    """A question in plain words, answered in plain words. Changes nothing: `actions` are buttons, each one a normal call of this API.
    It knows English, Hindi and Hinglish itself; Qwen on Ollama adds other languages."""
    return assistant.answer(req.text)


@router.post("/ask/live", response_class=StreamingResponse, responses={200: {"content": {"application/x-ndjson": {}}}})
def ask_live(req: AskRequest):
    """The same as /ask, but shows what it is doing. One JSON object per line: `{"step": {"n", "text", "result"}}` when a step starts and again
    when its result is known, then `{"answer": ...}` (the reply of /ask) or `{"error": ...}`."""
    lines = queue.SimpleQueue()

    def work():
        try:
            lines.put({"answer": assistant.answer(req.text, lambda step: lines.put({"step": step}))})
        except ApiError as e:
            lines.put({"error": {"code": e.code, "message": e.message, "details": e.details}})
        except Exception as e:
            log.error("POST /ask/live failed", exc_info=e)
            lines.put({"error": {"code": "internal_error", "message": "something went wrong inside the backend; see its log", "details": None}})

    def send():
        threading.Thread(target=work, daemon=True).start()
        while True:
            line = lines.get()
            yield json.dumps(line, ensure_ascii=False) + "\n"
            if "step" not in line:
                return
    return StreamingResponse(send(), media_type="application/x-ndjson", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/ask/status")
def status():
    """is the translator (Qwen on Ollama) there, and example questions"""
    return {"translator": translator.status(), "examples": texts.EXAMPLES[0]}

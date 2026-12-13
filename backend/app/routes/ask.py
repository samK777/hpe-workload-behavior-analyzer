import json
import queue
import threading

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ..errors import describe
from ..models import AskRequest
from ..services import assistant, online, texts

router = APIRouter(tags=["ask"])


@router.post("/ask")
def ask(req: AskRequest):
    """A question in plain words, answered in plain words. Changes nothing: `actions` are buttons, each one a normal call of this API.
    Groq, the online AI, writes the answer from what was measured here; without it our own answer is given (`answered_by`)."""
    return assistant.answer(req.text)


@router.post("/ask/live", response_class=StreamingResponse, responses={200: {"content": {"application/x-ndjson": {}}}})
def ask_live(req: AskRequest):
    """The same as /ask, but shows what it is doing. One JSON object per line: `{"step": {"n", "text", "result"}}` when a step starts and again
    when its result is known, then `{"answer": ...}` (the reply of /ask) or `{"error": ...}`."""
    lines = queue.SimpleQueue()

    def work():
        try:
            lines.put({"answer": assistant.answer(req.text, lambda step: lines.put({"step": step}))})
        except Exception as e:
            _, code, message, details = describe(e)
            lines.put({"error": {"code": code, "message": message, "details": details}})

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
    """is the online AI (Groq) active, and example questions"""
    return {"online": online.status(), "examples": texts.EXAMPLES[0]}

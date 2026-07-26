from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agents import sql_agent_answer
from rag import ask_rag
from dashboard import build_dashboard

app = FastAPI(title="RAG + SQL + Dashboard Multi-Agent Backend")

# Allow frontend to call backend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],   # for local dev
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ✅ INPUT MODEL (UPDATED)
class ChatIn(BaseModel):
    question: str
    mode: str   # ✅ added


@app.get("/api/health")
def health():
    return {"ok": True}


# ✅ MAIN CHAT FUNCTION (UPDATED)
@app.post("/api/chat")
def chat(payload: ChatIn):
    q = payload.question.strip()
    mode = payload.mode.lower()

    if mode == "sql":
        out = sql_agent_answer(q)
        return {
            "intent": "sql",
            **out
        }

    elif mode == "dashboard":
        dash = build_dashboard(q)
        return {
            "intent": "dashboard",
            "dashboard": dash
        }

    elif mode == "rag":
        r = ask_rag(q)
        return {
            "intent": "rag",
            **r
        }

    else:
        return {
            "error": "Invalid mode. Use one of: rag, sql, dashboard"
        }
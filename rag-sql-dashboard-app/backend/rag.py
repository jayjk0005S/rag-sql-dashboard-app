import httpx
import chromadb
from config import CHROMA_DIR, CHROMA_COLLECTION, OLLAMA_BASE_URL, EMBED_MODEL, LLM_MODEL, TOP_K

def ollama_embed(text: str):
    url = f"{OLLAMA_BASE_URL}/api/embeddings"
    payload = {"model": EMBED_MODEL, "prompt": text}
    with httpx.Client(timeout=60) as client:
        r = client.post(url, json=payload)
        r.raise_for_status()
        return r.json()["embedding"]

def ask_rag(question: str) -> dict:
    # Open persisted Chroma
    client = chromadb.PersistentClient(path=CHROMA_DIR)
    col = client.get_or_create_collection(CHROMA_COLLECTION)

    q_emb = ollama_embed(question)
    res = col.query(query_embeddings=[q_emb], n_results=TOP_K)

    docs = (res.get("documents") or [[]])[0]
    context = "\n\n".join(docs)

    prompt = f"""
Answer the question using ONLY the context below.
If the answer is not in the context, say: "Not found in provided context".

Context:
{context}

Question:
{question}

Answer:
"""
    url = f"{OLLAMA_BASE_URL}/api/generate"
    payload = {"model": LLM_MODEL, "prompt": prompt, "stream": False}
    with httpx.Client(timeout=180) as client_http:
        r = client_http.post(url, json=payload)
        r.raise_for_status()
        answer = r.json().get("response", "").strip()

    return {
        "answer": answer,
        "sources": docs
    }
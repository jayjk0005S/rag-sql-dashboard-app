import json
import re
import time
import httpx
from pydantic import BaseModel
from config import OLLAMA_BASE_URL, LLM_MODEL, DEFAULT_SCHEMA
from security import ensure_select_only
from db import run_sql


# ---------------- Ollama Call ----------------
def ollama_generate(prompt: str, max_retries: int = 3) -> str:
    print("🚀 USING UPDATED AGENTS.PY")
    url = f"{OLLAMA_BASE_URL}/api/generate"
    payload = {
        "model": LLM_MODEL,
        "prompt": prompt,
        "stream": False
    }

    last_error = None

    for attempt in range(max_retries):
        try:
            with httpx.Client(
                timeout=httpx.Timeout(
                    connect=30.0,
                    read=600.0,
                    write=60.0,
                    pool=60.0
                )
            ) as client:
                r = client.post(url, json=payload)
                r.raise_for_status()
                return r.json().get("response", "")
        except Exception as e:
            last_error = e
            print(f"❌ Ollama call failed on attempt {attempt + 1}/{max_retries}: {e}")

            if attempt < max_retries - 1:
                time.sleep(2)  # small pause before retry
            else:
                raise RuntimeError(f"Ollama failed after {max_retries} attempts: {last_error}")


# ---------------- Optional Intent Router ----------------
# Not needed if main.py is using manual mode selection,
# but keeping it here so the file stays complete and reusable.
class IntentOut(BaseModel):
    intent: str   # "dashboard" | "sql" | "rag"
    reason: str


def _extract_json(raw: str) -> dict:
    raw = raw.strip()
    try:
        return json.loads(raw)
    except Exception:
        a, b = raw.find("{"), raw.rfind("}")
        if a == -1 or b == -1:
            raise ValueError(f"Could not parse JSON from:\n{raw}")
        return json.loads(raw[a:b+1])


def classify_intent(question: str) -> IntentOut:
    prompt = f"""
Return ONLY valid JSON.

Classify the user question into one of:
- "dashboard": user wants charts/graphs/KPIs/visualisation/trends/breakdowns
- "sql": user wants exact numeric/table answer from the database
- "rag": user wants explanation/description from retrieved context (documents)

User question: {question}

JSON:
{{"intent":"dashboard|sql|rag","reason":"short"}}
"""
    raw = ollama_generate(prompt)
    data = _extract_json(raw)
    return IntentOut(**data)


# ---------------- SQL Agent ----------------
def clean_sql(raw_output: str) -> str:
    raw_output = raw_output.replace("```", "").strip()

    match = re.search(r"(SELECT[\s\S]*?;)", raw_output, re.IGNORECASE)
    if match:
        return match.group(1).strip()

    match2 = re.search(r"(SELECT[\s\S]*)", raw_output, re.IGNORECASE)
    if match2:
        sql = match2.group(1).strip()
        if not sql.endswith(";"):
            sql += ";"
        return sql

    raise ValueError(f"INVALID_SQL_GENERATED:\n{raw_output}")


def generate_sql_query(question: str, schema: str = DEFAULT_SCHEMA) -> str:
    prompt = f"""
You are a sqlite expert

Your task:
1. Understand the user question and keep same intent
2. Translate it into a valid SQLite SELECT query (NOT MySQL / PostgreSQL)
3. The database has ONLY ONE table: domains
4. Never invent columns — check carefully
5. If question is ambiguous, assume best logical interpretation
6. Strictly give an executable query for sqlite3
7. Choose the most suitable columns for the question
8. Check query carefully before giving whether it will run in sqlite3
9. Do NOT give explanations — only SQL
10. Do NOT pick wrong columns — read question carefully
11. DO NOT use INTERVAL, DATE_ADD, YEAR(), LEFT(), RIGHT()
12. Use SQLite-compatible syntax ONLY
13. Use DATE('now', '+7 days') ONLY when needed
14. Carefully handle conditions like >, >=, <, <=, !=
15. Data format example:
    Domain: a.tracary.com
    Registrar: GoDaddy.com, LLC
    Registered on: 2014-10-09 00:00:00
    Active for: 11 years
    Expires on: 2027-10-09 17:50:22+00:00

16. If question contains "expires in YYYY":
    use: substr(DateOfExpiry,1,4) = 'YYYY'

17. If question contains "does not expire in YYYY" or "doesn't expire in YYYY":
    use:
    DateOfExpiry IS NULL OR substr(DateOfExpiry,1,4) <> 'YYYY'

18. DO NOT use DATE(... '+1 year') for year queries
19. DO NOT compare to 'YYYY-01-01' for year-based filtering
20. Always ensure logical consistency:
    COUNT(expire in YYYY) + COUNT(not expire in YYYY) = TOTAL rows

21. Dates are TEXT → ALWAYS use:
    substr(DateOfExpiry,1,4)

22. For registration year:
    strftime('%Y', DateOfRegistration)

23. Table name is EXACTLY: domains

24. For total count ALWAYS use:
    SELECT COUNT(*) FROM domains

25. If the question asks for domains starting with a letter or prefix:
    use SQLite LIKE syntax
    Example:
    DomainName LIKE 'a%'

26. Do NOT use STARTS WITH, LEFT(), SUBSTRING(), or non-SQLite syntax for prefix matching

Rules:
- Only ONE SELECT statement
- No explanation
- No markdown
- End with semicolon
- Must be executable in sqlite3

Table schema:
{schema}

User Question:
{question}

SQL:
"""

    raw = ollama_generate(prompt)
    sql = clean_sql(raw)
    sql = ensure_select_only(sql)
    return sql


def explain_result(question: str, df) -> str:
    preview = df.head(10).to_string(index=False)

    prompt = f"""
You are a sqlite expert

STRICT INSTRUCTIONS:
- Give answer in clear bullet points
- Maximum 3 points
- No technical explanation
- No SQL explanation
- Directly answer the user question
- Mention the numeric result clearly
- Keep each point short (1 line)

User Question:
{question}

Query Result:
{preview}

Explanation:
"""
    return ollama_generate(prompt).strip()


def sql_agent_answer(question: str) -> dict:
    last_error = None

    for attempt in range(3):
        try:
            if attempt == 0:
                sql = generate_sql_query(question)
            else:
                retry_prompt = f"""
You are a sqlite expert.

The previous SQL query FAILED.

User question:
{question}

Previous error:
{last_error}

Fix the SQL.

IMPORTANT:
1. Use SQLite syntax ONLY
2. Table name is EXACTLY: domains
3. Return ONLY one valid SELECT query
4. End with semicolon
5. Do NOT use LEFT(), RIGHT(), STARTS WITH, YEAR(), INTERVAL, DATE_ADD
6. For year filters use: substr(DateOfExpiry,1,4)
7. For registration year use: strftime('%Y', DateOfRegistration)
8. For prefix matching, use:
   DomainName LIKE 'a%'
9. No explanation
10. No markdown

SQL:
"""
                raw = ollama_generate(retry_prompt)
                sql = clean_sql(raw)
                sql = ensure_select_only(sql)

            print(f"✅ SQL Attempt {attempt + 1}: {sql}")

            df = run_sql(sql)

            answer = explain_result(question, df)

            return {
                "answer": answer,
                "sql": sql,
                "rows": df.head(50).to_dict(orient="records"),
                "columns": list(df.columns)
            }

        except Exception as e:
            last_error = str(e)
            print(f"❌ SQL attempt {attempt + 1} failed: {last_error}")

            if attempt < 2:
                time.sleep(1)

    raise RuntimeError(f"SQL failed after retries: {last_error}")
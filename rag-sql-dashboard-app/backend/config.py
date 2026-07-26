import os

# ---- Ollama ----
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
LLM_MODEL = os.getenv("LLM_MODEL", "llama3:8b")
EMBED_MODEL = os.getenv("EMBED_MODEL", "nomic-embed-text")

# ---- Paths (important) ----
# Your repo structure:
# rag-sql-dashboard-app/
#   backend/
#   data/domain_analytics.db
SQLITE_PATH = os.getenv("SQLITE_PATH", "../data/domain_analytics.db")
CHROMA_DIR = os.getenv("CHROMA_DIR", "../data/chroma")
CHROMA_COLLECTION = os.getenv("CHROMA_COLLECTION", "domains")

TOP_K = int(os.getenv("TOP_K", "3"))

DEFAULT_SCHEMA = """
Table: domains

Columns:
DomainName TEXT
DateOfRegistration TEXT
Registrar TEXT
NoOfYears INTEGER
NameServers TEXT
DateOfExpiry TEXT
IP_Addresses TEXT

Notes:
- Dates are stored in ISO format (YYYY-MM-DD or with time).
- Use strftime('%Y', column) for extracting year in SQLite.
- For expiry-year filters: substr(DateOfExpiry,1,4) = 'YYYY'
- DomainName is unique.
"""
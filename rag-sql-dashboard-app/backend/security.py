import re

FORBIDDEN = {
    "DROP", "DELETE", "UPDATE", "INSERT", "ALTER", "TRUNCATE",
    "CREATE", "ATTACH", "DETACH", "PRAGMA", "REINDEX", "VACUUM"
}

def ensure_select_only(sql: str) -> str:
    if not sql:
        raise ValueError("Empty SQL")

    s = sql.strip()

    # allow WITH ... SELECT
    if not (re.match(r"^(SELECT)\b", s, re.IGNORECASE) or re.match(r"^(WITH)\b", s, re.IGNORECASE)):
        raise ValueError("Only SELECT queries are allowed")

    upper = s.upper()

    for word in FORBIDDEN:
        if re.search(rf"\b{word}\b", upper):
            raise ValueError(f"Unsafe SQL keyword detected: {word}")

    # strip trailing semicolon
    if s.endswith(";"):
        s = s[:-1].strip()

    # safety limit (avoid huge scans)
    if re.search(r"\bLIMIT\b", upper) is None:
        s = f"{s} LIMIT 500"

    return s

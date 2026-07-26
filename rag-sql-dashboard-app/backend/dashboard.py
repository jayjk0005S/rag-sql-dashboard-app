import json
import re
import time
import requests
import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots
from difflib import get_close_matches

from config import DEFAULT_SCHEMA
from security import ensure_select_only
from db import run_sql


# ---------------- LLaMA CALL ----------------

def call_llama(prompt, retries=3):
    url = "http://localhost:11434/api/generate"

    last_error = None

    for attempt in range(retries):
        try:
            response = requests.post(
                url,
                json={
                    "model": "llama3:8b",
                    "prompt": prompt,
                    "stream": False
                },
                timeout=(10, 300)
            )

            response.raise_for_status()
            data = response.json()

            print("✅ LLaMA OUTPUT:", data)

            return data.get("response", "")

        except Exception as e:
            last_error = str(e)
            print(f"❌ LLaMA attempt {attempt+1} failed: {last_error}")
            time.sleep(2)

    raise RuntimeError(f"LLaMA failed after retries: {last_error}")


# ---------------- JSON EXTRACTION + REPAIR ----------------

def extract_json(text):
    try:
        return json.loads(text)
    except:
        pass

    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError(f"Could not extract JSON.\nLLM Output was:\n{text}")

    json_text = match.group().strip()

    # ---- Repair common LLaMA mistakes ----
    # (SELECT ...)  -> "SELECT ..."
    json_text = re.sub(
        r"\(\s*(SELECT[\s\S]*?)\)",
        lambda m: json.dumps(m.group(1).strip()),
        json_text,
        flags=re.IGNORECASE
    )

    # wrong keys -> correct key
    json_text = re.sub(r'"query"\s*:', '"sql":', json_text)
    json_text = re.sub(r'"data"\s*:', '"sql":', json_text)
    json_text = re.sub(r'"value"\s*:', '"sql":', json_text)

    print("✅ FIXED JSON:", json_text)

    return json.loads(json_text)


# ---------------- PLAN GENERATION ----------------

def generate_dashboard_plan(question, schema=DEFAULT_SCHEMA):
    prompt = f"""
You are a strict data visualization planner.

Database Schema:
{schema}

User Question:
{question}

Rules:

1. Generate ONLY SELECT SQL queries and strictly executable queries
2. Use SQLite syntax.
3. Use strftime('%Y', column) for year extraction.
4. The SQL query MUST include all columns used in x and y.
5. The "x" and "y" fields MUST EXACTLY match column names returned by SQL.
6. If aggregation is needed, ALWAYS name it clearly using aliases (e.g., COUNT(*) as count).
7. NEVER use a column name in x/y that is not present in SQL output.
8. Always generate:
   - Dashboard title
   - Chart title
   - x axis column
   - y axis column
9. If user does not specify x/y → choose based on SQL output columns.
10. KPIs must return a single aggregated numeric value.
11. Line charts must use aggregated values (e.g., COUNT per year), not raw dates.
12. For pie charts:
    - SQL must return exactly 2 columns
    - First column → category (x)
    - Second column → numeric value (y)
13. You are generating SQL for a SQLite database.

STRICT RULES:
- Use ONLY SQLite-compatible functions
- DO NOT use MySQL/PostgreSQL functions like LEFT(), RIGHT(), REGEXP
- Use SUBSTR() instead of LEFT()
- Use LIKE instead of REGEXP
- Ensure all queries run in SQLite without modification
- Table name is EXACTLY: domains
- Never invent columns
- Valid columns are:
  DomainName, DateOfRegistration, Registrar, NoOfYears, NameServers, DateOfExpiry, IP_Addresses
- For expiry year extraction use: substr(DateOfExpiry,1,4)
- For registration year extraction use: strftime('%Y', DateOfRegistration)

OUTPUT RULES:
- SQL MUST ALWAYS be inside quotes
- ALWAYS use the key "sql"
- DO NOT use keys like "query", "data", or raw (SELECT ...)
- JSON must be strictly valid and parsable by json.loads()
- For KPI entries use:
  {{
    "title": "KPI Title",
    "sql": "SELECT ..."
  }}
- For chart entries use:
  {{
    "title": "Chart Title",
    "type": "bar|line|pie|scatter",
    "sql": "SELECT ...",
    "x": "column_name_from_sql",
    "y": "column_name_from_sql"
  }}

Return ONLY valid JSON:

{{
  "title": "Dashboard Title",
  "kpis": [
    {{
      "title": "KPI Title",
      "sql": "SELECT ..."
    }}
  ],
  "charts": [
    {{
      "title": "Chart Title",
      "type": "bar|line|pie|scatter",
      "sql": "SELECT ...",
      "x": "column_name_from_sql",
      "y": "column_name_from_sql"
    }}
  ]
}}
"""
    raw = call_llama(prompt)
    print("📊 PLAN:", raw)

    plan = extract_json(raw)

    # ---- normalise any leftover wrong keys ----
    for k in plan.get("kpis", []):
        if "value" in k and "sql" not in k:
            k["sql"] = k.pop("value")

    for c in plan.get("charts", []):
        if "query" in c and "sql" not in c:
            c["sql"] = c.pop("query")
        if "data" in c and "sql" not in c:
            c["sql"] = c.pop("data")

    return plan


# ---------------- VALIDATION ----------------

def validate_chart_sql(chart, df):
    chart_type = chart["type"].lower()
    if "pie" in chart_type:
        if len(df.columns) != 2:
            raise ValueError(
                f"Pie chart must return exactly 2 columns. Got {len(df.columns)}"
            )
    if any(t in chart_type for t in ["bar", "line", "scatter"]):
        if len(df.columns) < 2:
            raise ValueError(
                f"{chart_type} chart must return at least 2 columns."
            )


def validate_sql(sql):
    sql = ensure_select_only(sql)

    forbidden = ["DROP", "DELETE", "UPDATE", "INSERT", "ALTER"]
    for word in forbidden:
        if word in sql.upper():
            raise Exception("Unsafe SQL detected!")

    return sql


def calculate_grid(plan):
    total = len(plan["kpis"]) + len(plan["charts"])

    if total == 1:
        return 1, 1
    elif total <= 3:
        return 1, total
    elif total == 4:
        return 2, 2
    else:
        return 2, (total + 1) // 2


# ---------------- COLUMN FIX ----------------

def resolve_column(col, df_cols):
    if col in df_cols:
        return col

    match = get_close_matches(col, df_cols, n=1, cutoff=0.6)
    if match:
        return match[0]

    raise ValueError(f"Column '{col}' not found in result columns {list(df_cols)}")


# ---------------- TRACE CREATION ----------------

def create_trace(chart, df):
    chart_type_raw = chart.get("type", "").lower().strip()

    if "pie" in chart_type_raw:
        chart_type = "pie"
    elif "line" in chart_type_raw:
        chart_type = "line"
    elif "bar" in chart_type_raw:
        chart_type = "bar"
    elif "scatter" in chart_type_raw:
        chart_type = "scatter"
    else:
        raise ValueError(f"Unsupported chart type: {chart_type_raw}")

    x = resolve_column(chart.get("x"), df.columns)
    y = resolve_column(chart.get("y"), df.columns)

    if chart_type == "bar":
        return go.Bar(x=df[x], y=df[y], name=chart.get("title", "Chart"))
    elif chart_type == "line":
        return go.Scatter(x=df[x], y=df[y], mode="lines", name=chart.get("title", "Chart"))
    elif chart_type == "scatter":
        return go.Scatter(x=df[x], y=df[y], mode="markers", name=chart.get("title", "Chart"))
    elif chart_type == "pie":
        return go.Pie(labels=df[x], values=df[y], name=chart.get("title", "Chart"))


# ---------------- MAIN BACKEND-SAFE DASHBOARD ----------------

def build_dashboard(question: str):
    last_error = None

    for attempt in range(3):
        try:
            print(f"✅ Dashboard attempt {attempt+1}")

            plan = generate_dashboard_plan(question)

            title = plan.get("title", "Dashboard")
            kpis = plan.get("kpis", [])
            charts = plan.get("charts", [])

            total = len(kpis) + len(charts)

            result = {
                "title": title,
                "kpis": [],
                "charts": []
            }

            print(f"📊 {title}")

            # -------- SINGLE ITEM --------
            if total == 1:

                if kpis:
                    sql = validate_sql(kpis[0]["sql"])
                    print("✅ KPI SQL:", sql)

                    df = run_sql(sql)
                    value = None if df.empty else int(df.iloc[0, 0])

                    result["kpis"].append({
                        "title": kpis[0]["title"],
                        "value": value
                    })

                    return result

                if charts:
                    chart = charts[0]
                    sql = validate_sql(chart["sql"])
                    print("✅ CHART SQL:", sql)

                    df = run_sql(sql)
                    validate_chart_sql(chart, df)

                    if "pie" in chart["type"].lower() and len(df.columns) > 2:
                        df = df.iloc[:, :2]

                    fig = go.Figure(create_trace(chart, df))
                    fig.update_layout(height=600, width=900, title_text=chart.get("title", title))

                    result["charts"].append({
                        "title": chart.get("title", "Chart"),
                        "type": chart.get("type", "bar"),
                        "spec": json.loads(pio.to_json(fig))   # JSON-safe
                    })

                    return result

            # -------- MULTI ITEM --------
            rows, cols = calculate_grid(plan)

            specs = [[{"type": "xy"} for _ in range(cols)] for _ in range(rows)]

            for i, chart in enumerate(charts):
                row = i // cols
                col = i % cols

                if "pie" in chart.get("type", "").lower():
                    specs[row][col] = {"type": "domain"}

            fig = make_subplots(rows=rows, cols=cols, specs=specs)

            for i, chart in enumerate(charts):
                row = i // cols
                col = i % cols

                plot_row = row + 1
                plot_col = col + 1

                sql = validate_sql(chart["sql"])
                print("✅ CHART SQL:", sql)

                df = run_sql(sql)
                validate_chart_sql(chart, df)

                if "pie" in chart["type"].lower() and len(df.columns) > 2:
                    df = df.iloc[:, :2]

                trace = create_trace(chart, df)
                fig.add_trace(trace, row=plot_row, col=plot_col)

            # KPIs
            for k in kpis:
                sql = validate_sql(k["sql"])
                print("✅ KPI SQL:", sql)

                df = run_sql(sql)
                value = None if df.empty else int(df.iloc[0, 0])

                result["kpis"].append({
                    "title": k["title"],
                    "value": value
                })

            fig.update_layout(height=700, width=1200, title_text=title)

            # return each trace as separate chart JSON
            for idx, chart in enumerate(charts):
                single_fig = go.Figure()
                single_fig.add_trace(fig.data[idx])
                single_fig.update_layout(title=chart.get("title", f"Chart {idx+1}"))

                result["charts"].append({
                    "title": chart.get("title", f"Chart {idx+1}"),
                    "type": chart.get("type", "bar"),
                    "spec": json.loads(pio.to_json(single_fig))   # JSON-safe
                })

            return result

        except Exception as e:
            last_error = str(e)
            print(f"❌ Dashboard error on attempt {attempt+1}: {last_error}")
            time.sleep(1)

    raise RuntimeError(f"Dashboard failed after retries: {last_error}")

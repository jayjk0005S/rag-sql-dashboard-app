let currentMode = "dashboard";

function changeMode(mode) {
    currentMode = mode;

    document.getElementById("dashboard-tab")?.classList.remove("active-tab");
    document.getElementById("sql-tab")?.classList.remove("active-tab");
    document.getElementById("rag-tab")?.classList.remove("active-tab");
    document.getElementById(mode + "-tab")?.classList.add("active-tab");

    document.querySelectorAll(".nav-btn").forEach(btn => btn.classList.remove("active"));
    const index = { dashboard: 0, sql: 1, rag: 2 };
    const btns = document.querySelectorAll(".nav-btn");
    if (btns[index[mode]]) btns[index[mode]].classList.add("active");
}

function quickAsk(text) {
    document.getElementById("question").value = text;
}

function openInfo() {
    document.getElementById("infoModal").style.display = "flex";
}

function closeInfo() {
    document.getElementById("infoModal").style.display = "none";
}

async function runQuery() {
    const question = document.getElementById("question").value;
    const output = document.getElementById("chat-container");

    if (!question.trim()) {
        alert("Please enter a question");
        return;
    }

    output.innerHTML = `
        <div class="user-message">${question}</div>
        <div class="thinking">
            <div class="spinner"></div>
            Thinking...
        </div>
    `;

    try {
        const response = await fetch("http://127.0.0.1:8000/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
                question: question,
                mode: currentMode
            })
        });

        if (!response.ok) {
            const errText = await response.text();
            output.innerHTML = `
                <div class="user-message">${question}</div>
                <div class="bot-message" style="color:#ff6b6b;">
                    ❌ Server Error: ${errText}
                </div>
            `;
            return;
        }

        const data = await response.json();

        // ✅ DEBUG: log to console so you can see structure
        console.log("✅ BACKEND RESPONSE:", data);

        renderOutput(question, data);

    } catch (err) {
        output.innerHTML = `
            <div class="user-message">${question}</div>
            <div class="bot-message" style="color:#ff6b6b;">
                ❌ Backend not reachable: ${err.message}
            </div>
        `;
    }
}

function renderOutput(question, data) {
    const output = document.getElementById("chat-container");

    // ✅ UNWRAP: handle both {dashboard:{...}} and direct {title, kpis, charts}
    let dash = data;
    if (data.dashboard) {
        dash = data.dashboard;
    }

    // ✅ RAG
    if (currentMode === "rag") {
        output.innerHTML = `
            <div class="user-message">${question}</div>
            <div class="bot-message">
                <h3>🧠 RAG Answer</h3>
                <p>${data.answer || dash.answer || "No answer returned."}</p>
                ${data.sources ? `
                    <h4 style="margin-top:16px;">📄 Sources</h4>
                    <ul>
                        ${data.sources.map(s => `<li>${s}</li>`).join("")}
                    </ul>
                ` : ""}
            </div>
        `;
        return;
    }

    // ✅ SQL
    if (currentMode === "sql") {
        let tableHTML = "";

        let sqlData = data;
        if (data.sql_result) sqlData = data.sql_result;

        if (sqlData.columns && sqlData.rows && sqlData.rows.length > 0) {
            tableHTML = `
                <table>
                    <thead>
                        <tr>${sqlData.columns.map(c => `<th>${c}</th>`).join("")}</tr>
                    </thead>
                    <tbody>
                        ${sqlData.rows.slice(0, 50).map(row =>
                            `<tr>${sqlData.columns.map(c => `<td>${row[c] ?? ""}</td>`).join("")}</tr>`
                        ).join("")}
                    </tbody>
                </table>
            `;
        }

        output.innerHTML = `
            <div class="user-message">${question}</div>
            <div class="bot-message">
                <h3>🗄 SQL Result</h3>
                <pre>${sqlData.sql || data.sql || "No SQL"}</pre>
                <h4 style="margin-top:16px;">💬 Answer</h4>
                <p>${sqlData.answer || data.answer || "No answer"}</p>
                ${tableHTML}
            </div>
        `;
        return;
    }

    // ✅ DASHBOARD
    let kpiHTML = "";
    let chartDivs = "";

    console.log("📊 Dashboard data:", dash);
    console.log("📊 KPIs:", dash.kpis);
    console.log("📊 Charts:", dash.charts);

    // KPIs
    if (dash.kpis && dash.kpis.length > 0) {
        kpiHTML = `
            <div style="display:grid; grid-template-columns:repeat(auto-fit, minmax(200px, 1fr)); gap:16px; margin:16px 0;">
                ${dash.kpis.map(kpi => `
                    <div class="answer-card" style="text-align:center;">
                        <h4 style="color:#a0aec0; font-size:13px;">${kpi.title}</h4>
                        <h2 style="color:#a78bfa; font-size:32px; margin-top:8px;">${kpi.value ?? "-"}</h2>
                    </div>
                `).join("")}
            </div>
        `;
    }

    // Chart placeholders
    if (dash.charts && dash.charts.length > 0) {
        chartDivs = dash.charts.map((chart, i) => `
            <div class="answer-card" style="margin-top:16px;">
                <h3 style="color:white; margin-bottom:10px;">${chart.title || "Chart"}</h3>
                <div id="chart-${i}" style="width:100%; min-height:450px;"></div>
            </div>
        `).join("");
    }

    output.innerHTML = `
        <div class="user-message">${question}</div>
        <div class="bot-message">
            <h3>📊 ${dash.title || "Dashboard"}</h3>
            ${kpiHTML}
            ${chartDivs}
        </div>
    `;

    // ✅ RENDER CHARTS
    if (dash.charts && dash.charts.length > 0) {
        dash.charts.forEach((chart, i) => {
            setTimeout(() => {
                const el = document.getElementById("chart-" + i);

                console.log("🎨 Rendering chart-" + i, el, chart.spec);

                if (!el) {
                    console.error("❌ chart-" + i + " element not found!");
                    return;
                }

                if (!chart.spec || !chart.spec.data) {
                    console.error("❌ chart-" + i + " has no spec.data!");
                    el.innerHTML = '<p style="color:#ff6b6b;">Chart data missing</p>';
                    return;
                }

                Plotly.newPlot(
                    el,
                    chart.spec.data,
                    {
                        ...chart.spec.layout,
                        paper_bgcolor: "rgba(0,0,0,0)",
                        plot_bgcolor: "rgba(0,0,0,0)",
                        font: { color: "#e0e0e0", family: "Inter" },
                        margin: { t: 40, r: 20, b: 60, l: 60 },
                        xaxis: {
                            ...chart.spec.layout?.xaxis,
                            color: "#9ca3af",
                            gridcolor: "rgba(255,255,255,0.06)"
                        },
                        yaxis: {
                            ...chart.spec.layout?.yaxis,
                            color: "#9ca3af",
                            gridcolor: "rgba(255,255,255,0.06)"
                        }
                    },
                    {
                        responsive: true,
                        displaylogo: false
                    }
                );

                console.log("✅ chart-" + i + " rendered!");

            }, 300);
        });
    }
}
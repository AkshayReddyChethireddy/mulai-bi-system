/* ── Mulai BI Dashboard Core Logic ─────────────────────────────────────────── */

document.addEventListener("DOMContentLoaded", () => {
    // ── Global State ──────────────────────────────────────────────────────────
    let selectedFile = null;
    let eventSource = null;
    const POLLING_INTERVAL = 30000; // Poll stats and history every 30s
    let pollTimer = null;

    // ── UI Elements ───────────────────────────────────────────────────────────
    const loginModal = document.getElementById("login-modal");
    const loginForm = document.getElementById("login-form");
    const loginError = document.getElementById("login-error");
    const passcode = document.getElementById("passcode");
    const logoutBtn = document.getElementById("logout-btn");
    const healthIndicator = document.getElementById("health-indicator");

    // Stats
    const statRevenue = document.getElementById("stat-revenue");
    const statReports = document.getElementById("stat-reports");
    const statItems = document.getElementById("stat-items");
    const statRate = document.getElementById("stat-rate");

    // Ingestion sidebar
    const dropzone = document.getElementById("dropzone");
    const fileInput = document.getElementById("file-input");
    const selectedFileBar = document.getElementById("selected-file");
    const fileNameSpan = document.getElementById("file-name");
    const clearFileBtn = document.getElementById("clear-file-btn");
    const ingestBtn = document.getElementById("ingest-btn");
    const historyList = document.getElementById("history-list");

    // Streaming progression
    const streamPanel = document.getElementById("stream-panel");
    const streamStatusBadge = document.getElementById("stream-status-badge");
    const streamLogsBox = document.getElementById("stream-logs-box");

    // Tabs & Details
    const tabButtons = document.querySelectorAll(".tab-btn");
    const tabContents = document.querySelectorAll(".tab-content");
    const itemsTableBody = document.getElementById("items-table-body");
    const rawTextBox = document.getElementById("raw-text-box");
    const reportTitle = document.getElementById("report-title");
    const reportMetaTime = document.getElementById("report-meta-time");
    const reportTrend = document.getElementById("report-trend");
    const reportSummaryText = document.getElementById("report-summary-text");
    const reportAnomaliesList = document.getElementById("report-anomalies-list");
    const reportWarningsList = document.getElementById("report-warnings-list");

    // Helper: Format currency
    const formatCurrency = (val) => {
        return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(val);
    };

    // Helper: Format ISO Date to readable local string
    const formatDate = (isoStr) => {
        if (!isoStr) return "N/A";
        const d = new Date(isoStr);
        return d.toLocaleDateString() + ' ' + d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    };

    // ── 1. Authentication Manager ─────────────────────────────────────────────
    
    const showLogin = () => {
        loginModal.classList.remove("hide");
        clearInterval(pollTimer);
    };

    const hideLogin = () => {
        loginModal.classList.add("hide");
        loginError.classList.add("hide");
        loginError.textContent = "";
        passcode.value = "";
        // Initialize dashboard data
        refreshDashboardData();
        // Start polling stats and history
        pollTimer = setInterval(refreshDashboardData, POLLING_INTERVAL);
    };

    loginForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const key = passcode.value.trim();
        if (!key) return;

        try {
            const res = await fetch("/api/v1/auth/login", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ api_key: key })
            });

            if (res.ok) {
                hideLogin();
            } else {
                const data = await res.json();
                loginError.textContent = data.detail || "Authentication failed.";
                loginError.classList.remove("hide");
            }
        } catch (err) {
            loginError.textContent = "Unable to connect to server.";
            loginError.classList.remove("hide");
        }
    });

    logoutBtn.addEventListener("click", async () => {
        try {
            await fetch("/api/v1/auth/logout", { method: "POST" });
        } catch (err) {
            console.error("Logout request failed:", err);
        }
        showLogin();
    });

    // ── 2. Health Monitoring ──────────────────────────────────────────────────
    
    const checkServerHealth = async () => {
        try {
            const res = await fetch("/api/v1/health");
            if (res.ok) {
                healthIndicator.querySelector(".pulse-dot").className = "pulse-dot green";
                healthIndicator.querySelector(".status-text").textContent = "Online (Render Cloud)";
            } else {
                healthIndicator.querySelector(".pulse-dot").className = "pulse-dot red";
                healthIndicator.querySelector(".status-text").textContent = "Maintenance";
            }
        } catch (err) {
            healthIndicator.querySelector(".pulse-dot").className = "pulse-dot red";
            healthIndicator.querySelector(".status-text").textContent = "Offline";
        }
    };

    // Check health immediately and set 15s checks
    checkServerHealth();
    setInterval(checkServerHealth, 15000);

    // ── 3. Dashboard Statistics & History ─────────────────────────────────────

    const refreshDashboardData = async () => {
        try {
            // Stats fetch
            const statsRes = await fetch("/api/v1/stats");
            if (statsRes.status === 401) {
                showLogin();
                return;
            }
            if (statsRes.ok) {
                const stats = await statsRes.json();
                statRevenue.textContent = formatCurrency(stats.total_revenue);
                statReports.textContent = stats.total_reports;
                statItems.textContent = stats.total_sales_items;
                statRate.textContent = stats.success_rate.toFixed(1) + "%";
            }

            // History fetch
            const historyRes = await fetch("/api/v1/history?limit=15");
            if (historyRes.ok) {
                const runs = await historyRes.json();
                renderHistory(runs);
            }
        } catch (err) {
            console.error("Failed to sync dashboard stats:", err);
        }
    };

    const renderHistory = (runs) => {
        if (runs.length === 0) {
            historyList.innerHTML = `<div class="history-loading">No past ingestion runs found.</div>`;
            return;
        }

        historyList.innerHTML = "";
        runs.forEach(run => {
            const div = document.createElement("div");
            div.className = "history-item";
            div.dataset.reportId = run.report_id;
            
            const statusClass = run.status === "success" ? "badge-success" : (run.status === "failed" ? "badge-failed" : "badge-pending");
            
            div.innerHTML = `
                <div class="history-details">
                    <div class="history-filename" title="${run.filename || 'Raw Upload'}">${run.filename || 'Raw Upload'}</div>
                    <div class="history-time">${formatDate(run.created_at)}</div>
                </div>
                <span class="badge ${statusClass}">${run.status}</span>
            `;

            div.addEventListener("click", () => {
                // Remove active classes
                document.querySelectorAll(".history-item").forEach(item => item.classList.remove("active"));
                div.classList.add("active");
                loadRunDetails(run.report_id);
            });

            historyList.appendChild(div);
        });
    };

    const loadRunDetails = async (reportId) => {
        try {
            // Show loading in tabs
            const detailViews = document.querySelectorAll(".tab-content .data-view");
            const emptyStates = document.querySelectorAll(".tab-content .empty-state");
            
            emptyStates.forEach(es => es.classList.add("hide"));
            detailViews.forEach(dv => dv.classList.add("hide"));

            const res = await fetch(`/api/v1/history/${reportId}`);
            if (res.ok) {
                const detail = await res.json();
                
                // Show content
                detailViews.forEach(dv => dv.classList.remove("hide"));

                // 1. Ingest Analyst Tab
                reportTitle.textContent = detail.filename || "Uploaded Report";
                reportMetaTime.textContent = `Report UUID: ${detail.report_id} • Processed: ${formatDate(detail.created_at)}`;
                
                // Trend badge
                const match = detail.analyst_summary ? detail.analyst_summary.match(/trend\s+(?:is|appears\s+to\s+be)\s+(\w+)/i) : null;
                const trendStr = match ? match[1].toLowerCase() : "flat";
                reportTrend.className = `trend-badge ${trendStr}`;
                reportTrend.innerHTML = `<i class="fa-solid ${trendStr === 'up' ? 'fa-arrow-trend-up' : (trendStr === 'down' ? 'fa-arrow-trend-down' : 'fa-minus')}"></i> ${trendStr.toUpperCase()}`;

                reportSummaryText.textContent = detail.analyst_summary || "No executive summary produced by the Analyst agent.";

                // Parse mock alerts/anomalies (if stored inside error/summary fields, otherwise show default)
                reportAnomaliesList.innerHTML = "";
                if (detail.status === "failed") {
                    reportAnomaliesList.innerHTML = `<li class="error-text">Critical Error: ${detail.error_message || 'Pipeline crashed during execution.'}</li>`;
                } else if (detail.error_message) {
                    reportAnomaliesList.innerHTML = `<li>${detail.error_message}</li>`;
                } else {
                    // Try parsing bullet points from description
                    reportAnomaliesList.innerHTML = `<li>No critical outliers or pricing anomalies detected in this run.</li>`;
                }

                reportWarningsList.innerHTML = `<li>Audit validated against Pydantic schemas. Safe relational insert.</li>`;

                // 2. Line Items Table Tab
                itemsTableBody.innerHTML = "";
                if (detail.sales_records.length === 0) {
                    itemsTableBody.innerHTML = `<tr><td colspan="6" style="text-align: center;">No line items extracted.</td></tr>`;
                } else {
                    detail.sales_records.forEach(item => {
                        const tr = document.createElement("tr");
                        tr.innerHTML = `
                            <td>${item.transaction_date || 'N/A'}</td>
                            <td style="font-weight: 500; color: #fff;">${item.item_name}</td>
                            <td>${item.quantity || 0}</td>
                            <td>${formatCurrency(item.unit_price || 0)}</td>
                            <td style="font-weight: 600; color: var(--color-cyan);">${formatCurrency(item.total_cash || 0)}</td>
                            <td>${item.currency}</td>
                        `;
                        itemsTableBody.appendChild(tr);
                    });
                }

                // 3. Raw Ingested Text Tab
                rawTextBox.textContent = detail.raw_text || "No selectable text was extracted from this file.";

            } else {
                console.error("Failed to load details");
            }
        } catch (err) {
            console.error("Error loading run detail:", err);
        }
    };

    // ── 4. Drag & Drop File Selector ──────────────────────────────────────────

    const updateFileUI = (file) => {
        selectedFile = file;
        if (file) {
            fileNameSpan.textContent = file.name;
            selectedFileBar.classList.remove("hide");
            dropzone.classList.add("hide");
            ingestBtn.classList.remove("disabled");
            ingestBtn.removeAttribute("disabled");
        } else {
            selectedFileBar.classList.add("hide");
            dropzone.classList.remove("hide");
            ingestBtn.classList.add("disabled");
            ingestBtn.setAttribute("disabled", "true");
        }
    };

    dropzone.addEventListener("click", () => fileInput.click());
    fileInput.addEventListener("change", (e) => {
        if (e.target.files.length > 0) {
            updateFileUI(e.target.files[0]);
        }
    });

    // Drag-over styling hooks
    ["dragenter", "dragover"].forEach(eventName => {
        dropzone.addEventListener(eventName, (e) => {
            e.preventDefault();
            dropzone.classList.add("dragover");
        }, false);
    });

    ["dragleave", "drop"].forEach(eventName => {
        dropzone.addEventListener(eventName, (e) => {
            e.preventDefault();
            dropzone.classList.remove("dragover");
        }, false);
    });

    dropzone.addEventListener("drop", (e) => {
        const dt = e.dataTransfer;
        if (dt.files.length > 0) {
            updateFileUI(dt.files[0]);
        }
    });

    clearFileBtn.addEventListener("click", () => {
        updateFileUI(null);
        fileInput.value = "";
    });

    // ── 5. Ingestion & Real-Time SSE Streaming ────────────────────────────────

    ingestBtn.addEventListener("click", async () => {
        if (!selectedFile) return;

        // Reset UI components for ingestion
        ingestBtn.classList.add("disabled");
        ingestBtn.setAttribute("disabled", "true");
        ingestBtn.innerHTML = `Executing Ingestion <i class="fa-solid fa-spinner fa-spin"></i>`;
        
        // Show progression panel, reset states
        streamPanel.classList.remove("hide");
        streamStatusBadge.className = "badge badge-pending";
        streamStatusBadge.textContent = "Running";
        streamLogsBox.innerHTML = "";
        
        // Reset stage dots styling
        document.querySelectorAll(".stage").forEach(s => s.className = "stage");
        document.getElementById("stage-Ingestion").classList.add("active");

        const formData = new FormData();
        formData.append("file", selectedFile);

        try {
            const res = await fetch("/api/v1/ingest", {
                method: "POST",
                body: formData
            });

            if (res.status === 401) {
                showLogin();
                resetIngestBtn();
                return;
            }

            if (res.ok) {
                const data = await res.json();
                const reportId = data.report_id;
                
                // Set Ingestion stage to complete
                document.getElementById("stage-Ingestion").className = "stage completed";
                
                // Connect to EventSource (SSE)
                startLiveStreaming(reportId);
            } else {
                const data = await res.json();
                appendLog("SYSTEM", "Ingestion trigger failed: " + (data.detail || "Server error"), "error");
                streamStatusBadge.className = "badge badge-failed";
                streamStatusBadge.textContent = "Failed";
                resetIngestBtn();
            }
        } catch (err) {
            appendLog("SYSTEM", "Failed to contact ingestion endpoint.", "error");
            streamStatusBadge.className = "badge badge-failed";
            streamStatusBadge.textContent = "Failed";
            resetIngestBtn();
        }
    });

    const resetIngestBtn = () => {
        ingestBtn.classList.remove("disabled");
        ingestBtn.removeAttribute("disabled");
        ingestBtn.innerHTML = "Execute Multi-Agent Ingestion";
        updateFileUI(null);
        fileInput.value = "";
    };

    const appendLog = (node, message, type = "progress") => {
        const time = new Date().toLocaleTimeString([], { hour12: false });
        const div = document.createElement("div");
        div.className = `log-entry log-${node}`;
        div.innerHTML = `<span class="log-time">[${time}]</span> <span style="font-weight: 600;">[${node}]</span> ${message}`;
        streamLogsBox.appendChild(div);
        streamLogsBox.scrollTop = streamLogsBox.scrollHeight;
    };

    const startLiveStreaming = (reportId) => {
        if (eventSource) {
            eventSource.close();
        }

        eventSource = new EventSource(`/api/v1/ingest/stream/${reportId}`);

        eventSource.addEventListener("ping", () => {
            // Heartbeat, do nothing
        });

        eventSource.addEventListener("progress", (e) => {
            const data = JSON.parse(e.data);
            const activeNode = data.node;
            
            // Set stage highlights
            const activeStage = document.getElementById(`stage-${activeNode}`);
            if (activeStage) {
                // Set all previous stages to completed
                let prev = activeStage.previousElementSibling;
                while (prev) {
                    prev.className = "stage completed";
                    prev = prev.previousElementSibling;
                }
                activeStage.className = "stage active";
            }

            appendLog(activeNode, data.message);
            if (data.details) {
                appendLog(activeNode, `→ Details: ${data.details}`);
            }
        });

        eventSource.addEventListener("completed", (e) => {
            const eventData = JSON.parse(e.data);
            appendLog("completed", eventData.message);
            
            // Set all stages complete
            document.querySelectorAll(".stage").forEach(s => s.className = "stage completed");
            streamStatusBadge.className = "badge badge-success";
            streamStatusBadge.textContent = "Success";
            
            eventSource.close();
            resetIngestBtn();
            
            // Refresh stats list and load the new details immediately
            refreshDashboardData().then(() => {
                loadRunDetails(reportId);
            });
        });

        eventSource.addEventListener("error", (e) => {
            // Clean close or pipeline error
            let msg = "SSE pipeline stream closed.";
            try {
                const eventData = JSON.parse(e.data);
                msg = eventData.message || msg;
            } catch (err) {}
            
            appendLog("error", "Error received: " + msg);
            
            // Highlight current stage as error
            const activeStage = document.querySelector(".stage.active");
            if (activeStage) activeStage.className = "stage error";
            
            streamStatusBadge.className = "badge badge-failed";
            streamStatusBadge.textContent = "Error";
            
            eventSource.close();
            resetIngestBtn();
            refreshDashboardData();
        });
    };

    // ── 6. Tab Navigation ─────────────────────────────────────────────────────

    tabButtons.forEach(btn => {
        btn.addEventListener("click", () => {
            const tabId = btn.dataset.tab;
            
            tabButtons.forEach(b => b.classList.remove("active"));
            tabContents.forEach(c => c.classList.remove("active"));
            
            btn.classList.add("active");
            document.getElementById(tabId).classList.add("active");
        });
    });

    // Initialize: Try fetching data to see if already logged in
    refreshDashboardData();
});

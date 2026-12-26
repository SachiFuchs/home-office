/* Home-Office Standard Life (Vertragsdaten, Vertragswerte, Prognosen, Historie & Live-Portal-Import) */

(() => {
  "use strict";

  const slState = {
    overview: null,
    importState: null,
    viewport: { width: 1280, height: 820 },
    ws: null,
    wsReconnectTimer: null,
  };

  const els = {
    navWarn: document.getElementById("nav-standard-life-warn"),
    navBadge: document.getElementById("nav-standard-life-badge"),

    // Overview
    title: document.getElementById("sl-overview-title"),
    subtitle: document.getElementById("sl-overview-subtitle"),
    freshnessBanner: document.getElementById("sl-freshness-banner"),
    kpis: document.getElementById("sl-overview-kpis"),
    forecasts: document.getElementById("sl-forecasts-wrap"),
    history: document.getElementById("sl-history-wrap"),
    detailsBody: document.getElementById("sl-details-body"),
    btnQuickImport: document.getElementById("btn-sl-quick-import"),
    btnQuickRefresh: document.getElementById("btn-sl-quick-refresh"),
    btnCardImport: document.getElementById("btn-sl-card-import"),

    // Import view
    btnImportBack: document.getElementById("btn-import-sl-back"),
    impStatusPill: document.getElementById("sl-import-status-pill"),
    optExternal: document.getElementById("opt-sl-external"),
    btnStart: document.getElementById("btn-sl-start"),
    btnPlaceholderStart: document.getElementById("btn-sl-placeholder-start"),
    btnExtract: document.getElementById("btn-sl-extract"),
    btnClose: document.getElementById("btn-sl-close"),
    btnCancel: document.getElementById("btn-sl-cancel"),
    instructionText: document.getElementById("sl-instruction-text"),
    stepList: document.getElementById("sl-step-list"),
    logBox: document.getElementById("sl-log-box"),
    browserCanvas: document.getElementById("sl-browser-canvas"),
    browserPlaceholder: document.getElementById("sl-browser-placeholder"),
    browserUrlBar: document.getElementById("sl-browser-url-bar"),
    browserConnPill: document.getElementById("sl-browser-conn-pill"),
    btnBrowserBack: document.getElementById("btn-sl-browser-back"),
    btnBrowserReload: document.getElementById("btn-sl-browser-reload"),
  };

  function shell() {
    return window.HomeOfficeShell;
  }

  function formatCompactEur(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return new Intl.NumberFormat("de-DE", {
      style: "currency",
      currency: "EUR",
      maximumFractionDigits: 0,
    }).format(Number(val));
  }

  async function loadOverview() {
    try {
      const data = await shell().apiJson("/api/versicherungen/standard-life");
      slState.overview = data;
      updateNavBadges(data);
      return data;
    } catch {
      return null;
    }
  }

  function updateNavBadges(data) {
    if (!data) return;
    const latest = data.latest || {};
    const values = latest.values || {};
    if (els.navBadge) {
      els.navBadge.textContent =
        values.surrender_value_eur !== null && values.surrender_value_eur !== undefined
          ? formatCompactEur(values.surrender_value_eur)
          : `${data.snapshot_count || 0}`;
    }
    if (els.navWarn) {
      els.navWarn.hidden = !data.is_stale;
      els.navWarn.title = data.last_updated
        ? `Letzter Standard-Life-Abruf: ${shell().formatDateTime(data.last_updated)} (> 1 Tag alt)`
        : "Standard Life wurde noch nicht aus dem Portal abgerufen";
    }
  }

  function renderScenarioTable(title, subtitle, scenarios) {
    const { escapeHtml, formatMoney } = shell();
    if (!scenarios || !scenarios.length) {
      return "";
    }
    const headers = scenarios.map((s) => `<th class="col-right">${escapeHtml(s.rate_label || "")}</th>`).join("");
    const vals = scenarios
      .map((s) => {
        const txt =
          s.value_eur !== null && s.value_eur !== undefined
            ? formatMoney(s.value_eur, "EUR")
            : s.value_label || "–";
        return `<td class="col-right"><strong>${escapeHtml(txt)}</strong></td>`;
      })
      .join("");

    return `
      <div class="card card-table" style="margin-bottom: 12px;">
        <div class="card-header-inline">
          <span class="card-title">${escapeHtml(title)}</span>
          ${subtitle ? `<span class="subtitle">${escapeHtml(subtitle)}</span>` : ""}
        </div>
        <div class="accounts-table-inline">
          <table class="accounts-table">
            <thead>
              <tr>
                <th>Wertzuwachs</th>
                ${headers}
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Illustrierte Leistung</td>
                ${vals}
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  function renderOverview() {
    const data = slState.overview;
    if (!data) return;
    const { escapeHtml, formatMoney, formatDateTime, formatAgeHint, renderFreshnessBanner } = shell();
    const latest = data.latest || null;
    const contract = (latest && latest.contract) || {};
    const fields = contract.fields || {};
    const values = (latest && latest.values) || {};
    const history = (latest && latest.history) || [];

    const policyNo = contract.policy_number || "–";
    if (els.title) {
      els.title.textContent = policyNo !== "–" ? `Standard Life · Vertrag ${policyNo}` : "Standard Life · Übersicht";
    }
    if (els.subtitle) {
      const prod = fields["Produktname"] ? ` · Tarif ${fields["Produktname"]}` : "";
      els.subtitle.textContent = `Lebens- & Rentenversicherung${prod}`;
    }

    renderFreshnessBanner(els.freshnessBanner, data, {
      label: "Standard-Life-Daten",
      actionLabel: "↓ Portal-Import",
      onAction: () => shell().switchView("import-standard-life"),
    });

    if (!latest) {
      els.kpis.innerHTML = `<div class="empty-state">Noch kein Portal-Snapshot vorhanden. Klicke auf „↓ Portal-Import“, um Daten aus My Standard Life auszulesen.</div>`;
      els.forecasts.innerHTML = "";
      els.history.innerHTML = "";
      els.detailsBody.innerHTML = `
        <div class="detail-section">
          <h3>Dokument-Ordner</h3>
          <div class="detail-kv"><span class="k">Pfad</span><span class="v"><code>${escapeHtml(data.source_root || "–")}</code></span></div>
          <div class="detail-kv"><span class="k">Lokale Dateien</span><span class="v">${escapeHtml(String(data.local_document_count ?? 0))}</span></div>
        </div>
      `;
      return;
    }

    const asOf = values.as_of_date ? `Stand ${values.as_of_date}` : "Aktuell";
    const returnPeriod = values.avg_annual_return_period
      ? `${values.avg_annual_return_period.from} – ${values.avg_annual_return_period.to}`
      : "Investierte Beiträge";

    els.kpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Rückkaufswert (${escapeHtml(asOf)})</span>
        <strong class="kpi-value amount-pos">${escapeHtml(formatMoney(values.surrender_value_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">${escapeHtml(returnPeriod)}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Ø Jährliche Rendite</span>
        <strong class="kpi-value">${values.avg_annual_return_percent !== null && values.avg_annual_return_percent !== undefined ? `${String(values.avg_annual_return_percent).replace(".", ",")} % p.a.` : "–"}</strong>
        <span class="kpi-sub">Nach Kosten (With-Profits)</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Garant. Ablaufleistung</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.guaranteed_maturity_value_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Zum ${escapeHtml(fields["Ablaufdatum"] || "Ablaufdatum")}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Garant. Abrufsumme</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.guaranteed_call_date_value_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Zum ${escapeHtml(fields["Abrufdatum"] || "Abrufdatum")}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Garantierter Beitrag</span>
        <strong class="kpi-value">${escapeHtml(fields["Garantierter Beitrag"] || "–")}</strong>
        <span class="kpi-sub">Dynamik: ${escapeHtml(fields["Jährliche Beitragsdynamik"] || "–")}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Garant. Todesfallsumme</span>
        <strong class="kpi-value">${escapeHtml(fields["Garantierte Todesfallsumme"] || "–")}</strong>
        <span class="kpi-sub">Bis ${escapeHtml(fields["Die garantierte Todesfallsumme ist versichert bis zum"] || "–")}</span>
      </div>
    `;

    // Prognosewerte / Auszahlungsdaten
    els.forecasts.innerHTML =
      renderScenarioTable(
        "Prognose · Ablaufleistung im Erlebensfall",
        fields["Ablaufdatum"] ? `Ablaufdatum ${fields["Ablaufdatum"]} (Alter ${fields["Alter zum Ablaufdatum"] || "–"})` : "",
        values.illustrative_maturity
      ) +
      renderScenarioTable(
        "Prognose · Kapitalleistung zum Abrufdatum",
        fields["Abrufdatum"] ? `Abrufdatum ${fields["Abrufdatum"]} (Alter ${fields["Alter zum Abrufdatum"] || "–"})` : "",
        values.illustrative_call_date
      );

    // Historie
    if (history.length) {
      const hRows = history
        .map(
          (row) => `
          <tr>
            <td><strong>${escapeHtml(row.effective_date || "–")}</strong></td>
            <td>${escapeHtml(row.reason || "–")}</td>
          </tr>`
        )
        .join("");
      els.history.innerHTML = `
        <div class="card card-table">
          <div class="card-header-inline">
            <span class="card-title">Historie (Vertragsänderungen)</span>
            <span class="subtitle">${history.length} Einträge</span>
          </div>
          <div class="accounts-table-inline">
            <table class="accounts-table">
              <thead>
                <tr>
                  <th>Wirksamkeitsdatum</th>
                  <th>Änderungsgrund</th>
                </tr>
              </thead>
              <tbody>${hRows}</tbody>
            </table>
          </div>
        </div>
      `;
    } else {
      els.history.innerHTML = "";
    }

    // Right details pane: komplette Vertragsdaten & Auszahlungsdaten
    const kv = (k, v) =>
      v ? `<div class="detail-kv"><span class="k">${escapeHtml(k)}</span><span class="v">${escapeHtml(v)}</span></div>` : "";

    els.detailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount amount-pos">${escapeHtml(formatMoney(values.surrender_value_eur ?? 0, "EUR"))}</div>
          <div class="detail-counterparty-title">Vertrag ${escapeHtml(policyNo)} · ${escapeHtml(fields["Produktname"] || "Standard Life")}</div>
          <div class="subtitle">Rückkaufswert Stand ${escapeHtml(values.as_of_date || "–")} · Letzter Abruf ${escapeHtml(formatDateTime(data.last_updated))} (${escapeHtml(formatAgeHint(data.age_hours))})</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Auszahlungs- &amp; Laufzeitdaten</h3>
        ${kv("Versicherungsbeginn", fields["Versicherungsbeginn"])}
        ${kv("Eintrittsalter", fields["Eintrittsalter"])}
        ${kv("Abrufdatum", fields["Abrufdatum"] ? `${fields["Abrufdatum"]} (Alter ${fields["Alter zum Abrufdatum"] || "–"})` : "")}
        ${kv("Ablaufdatum", fields["Ablaufdatum"] ? `${fields["Ablaufdatum"]} (Alter ${fields["Alter zum Ablaufdatum"] || "–"})` : "")}
        ${kv("Letzte Beitragszahlung", fields["Datum der letzten Beitragszahlung"])}
        ${kv("Beitragszahlungsdauer", fields["Beitragszahlungsdauer in Jahren"] ? `${fields["Beitragszahlungsdauer in Jahren"]} Jahre` : "")}
      </div>

      <div class="detail-section">
        <h3>Allgemeine Vertragsdaten</h3>
        ${kv("Vertragsnummer", policyNo)}
        ${kv("Versicherungsnehmer", fields["Versicherungsnehmer"])}
        ${kv("Versicherte Person", fields["Versicherte Person"])}
        ${kv("Produktname", fields["Produktname"])}
        ${kv("Kapitalanlage", fields["Kapitalanlage"])}
        ${kv("Garantierter Beitrag", fields["Garantierter Beitrag"])}
        ${kv("Jährliche Beitragsdynamik", fields["Jährliche Beitragsdynamik"])}
      </div>

      <div class="detail-section">
        <h3>Leistungen im Todesfall</h3>
        ${kv("Garantierte Todesfallsumme", fields["Garantierte Todesfallsumme"])}
        ${kv("Versichert bis", fields["Die garantierte Todesfallsumme ist versichert bis zum"])}
        ${kv("Planmäßige Erhöhung", fields["Jährliche planmäßige Erhöhung der garantierten Todesfallsumme"])}
        ${kv("Tarif", fields["Tarif"])}
        ${kv("Step Up", fields["Step Up"])}
      </div>

      <div class="detail-section">
        <h3>Bankverbindung &amp; Bezugsrecht</h3>
        ${kv("Geldinstitut", fields["Geldinstitut"])}
        ${kv("Beitragszahler", fields["Beitragszahler"])}
        ${kv("IBAN", fields["IBAN"])}
        ${kv("Bezugsrecht bei Ablauf", fields["Bei Ablauf"])}
        ${kv("Bezugsrecht bei Tod", fields["Bei Tod der Versicherten Person"])}
      </div>

      <div class="detail-section">
        <h3>Lokale Dokumente &amp; Snapshots</h3>
        ${kv("Dokument-Ordner", data.source_root || "–")}
        ${kv("Dateien im Ordner", String(data.local_document_count ?? 0))}
        ${kv("Gespeicherte Snapshots", String(data.snapshot_count ?? 0))}
        ${kv("Aktuelle Snapshot-Datei", latest.file || "–")}
      </div>
    `;
  }

  // ---------- Live-Browser Portal Import ----------

  function renderImportState(st) {
    if (!st) return;
    slState.importState = st;
    if (st.viewport) slState.viewport = st.viewport;

    const { escapeHtml } = shell();
    const statusMap = {
      idle: { label: "Bereit", cls: "pill-muted" },
      starting: { label: "Startet …", cls: "pill-warn" },
      browsing: { label: "Aktiv (Browser)", cls: "pill-ok" },
      extracting: { label: "Liest aus …", cls: "pill-warn" },
      done: { label: "Gespeichert", cls: "pill-ok" },
      error: { label: "Fehler", cls: "pill-warn" },
    };
    const badge = statusMap[st.status] || statusMap.idle;
    if (els.impStatusPill) {
      els.impStatusPill.textContent = badge.label;
      els.impStatusPill.className = `pill ${badge.cls}`;
    }

    if (els.instructionText) els.instructionText.textContent = st.instruction || "";
    if (els.browserUrlBar && st.current_url) els.browserUrlBar.value = st.current_url;

    const open = Boolean(st.browser_open);
    const busy = st.status === "starting" || st.status === "extracting";
    if (els.btnStart) els.btnStart.hidden = open;
    if (els.btnExtract) {
      els.btnExtract.hidden = !open;
      els.btnExtract.disabled = busy;
    }
    if (els.btnClose) {
      els.btnClose.hidden = !open;
      els.btnClose.disabled = busy;
    }
    if (els.btnCancel) els.btnCancel.hidden = !open;
    if (els.browserPlaceholder) els.browserPlaceholder.hidden = open;

    if (els.stepList && Array.isArray(st.steps)) {
      els.stepList.innerHTML = st.steps
        .map((step) => {
          let cls = "";
          if (st.step_index > step.index || st.status === "done") cls = "is-done";
          else if (st.step_index === step.index) cls = "is-active";
          return `
            <li class="step-item ${cls}">
              <div class="step-title">${escapeHtml(step.title)}</div>
              <div class="step-desc">${escapeHtml(step.description)}</div>
            </li>`;
        })
        .join("");
    }

    if (els.logBox) {
      const logs = st.logs || [];
      els.logBox.innerHTML = logs.length
        ? logs
            .map((l) => `<div class="log-line"><span class="log-time">[${escapeHtml(l.time)}]</span> ${escapeHtml(l.text)}</div>`)
            .join("")
        : '<div class="empty-state-inline">Noch keine Einträge.</div>';
      els.logBox.scrollTop = els.logBox.scrollHeight;
    }
  }

  async function loadImportState() {
    try {
      const st = await shell().apiJson("/api/import/standard-life/state");
      renderImportState(st);
    } catch {
      // ignore
    }
  }

  function connectBrowserWebSocket() {
    if (slState.ws && (slState.ws.readyState === WebSocket.OPEN || slState.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/import/standard-life`);
    slState.ws = ws;

    ws.onopen = () => {
      if (els.browserConnPill) {
        els.browserConnPill.textContent = "Verbunden";
        els.browserConnPill.className = "pill pill-ok";
      }
    };
    ws.onclose = () => {
      if (els.browserConnPill) {
        els.browserConnPill.textContent = "Getrennt";
        els.browserConnPill.className = "pill pill-muted";
      }
      slState.ws = null;
    };
    ws.onmessage = (event) => {
      let msg = null;
      try {
        msg = JSON.parse(event.data);
      } catch {
        return;
      }
      if (msg.type === "state") {
        renderImportState(msg.state);
      } else if (msg.type === "frame" && msg.data && els.browserCanvas) {
        const ctx = els.browserCanvas.getContext("2d");
        const img = new Image();
        img.onload = () => {
          if (els.browserCanvas.width !== slState.viewport.width || els.browserCanvas.height !== slState.viewport.height) {
            els.browserCanvas.width = slState.viewport.width;
            els.browserCanvas.height = slState.viewport.height;
          }
          ctx.drawImage(img, 0, 0, els.browserCanvas.width, els.browserCanvas.height);
        };
        img.src = `data:image/jpeg;base64,${msg.data}`;
      }
    };
  }

  function sendWs(payload) {
    if (slState.ws && slState.ws.readyState === WebSocket.OPEN) {
      slState.ws.send(JSON.stringify(payload));
    }
  }

  function initBrowserInput() {
    const canvas = els.browserCanvas;
    if (!canvas) return;
    const toCoords = (e) => {
      const rect = canvas.getBoundingClientRect();
      return {
        x: Math.round(((e.clientX - rect.left) / rect.width) * slState.viewport.width),
        y: Math.round(((e.clientY - rect.top) / rect.height) * slState.viewport.height),
      };
    };
    canvas.addEventListener("mousedown", (e) => {
      canvas.focus();
      const { x, y } = toCoords(e);
      sendWs({ type: "mouse_down", x, y, button: e.button === 2 ? "right" : "left", clickCount: e.detail || 1 });
    });
    canvas.addEventListener("mouseup", (e) => {
      const { x, y } = toCoords(e);
      sendWs({ type: "mouse_up", x, y, button: e.button === 2 ? "right" : "left", clickCount: e.detail || 1 });
    });
    canvas.addEventListener("mousemove", (e) => {
      if (e.buttons) {
        const { x, y } = toCoords(e);
        sendWs({ type: "mouse_move", x, y });
      }
    });
    canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      const { x, y } = toCoords(e);
      sendWs({ type: "wheel", x, y, deltaX: e.deltaX, deltaY: e.deltaY });
    });
    canvas.addEventListener("keydown", (e) => {
      e.preventDefault();
      sendWs({
        type: "key_down",
        key: e.key,
        code: e.code,
        altKey: e.altKey,
        ctrlKey: e.ctrlKey,
        metaKey: e.metaKey,
        shiftKey: e.shiftKey,
      });
    });
    if (els.btnBrowserBack) els.btnBrowserBack.addEventListener("click", () => sendWs({ type: "go_back" }));
    if (els.btnBrowserReload) els.btnBrowserReload.addEventListener("click", () => sendWs({ type: "reload" }));
  }

  function init() {
    const goImport = () => shell().switchView("import-standard-life");
    if (els.btnQuickImport) els.btnQuickImport.addEventListener("click", goImport);
    if (els.btnCardImport) els.btnCardImport.addEventListener("click", goImport);
    if (els.btnQuickRefresh) {
      els.btnQuickRefresh.addEventListener("click", async () => {
        await loadOverview();
        renderOverview();
      });
    }
    if (els.btnImportBack) {
      els.btnImportBack.addEventListener("click", () => shell().switchView("ins-standard-life"));
    }

    const startPortal = async () => {
      connectBrowserWebSocket();
      const st = await shell().apiJson("/api/import/standard-life/start", {
        method: "POST",
        body: JSON.stringify({ external_window: Boolean(els.optExternal && els.optExternal.checked) }),
      });
      renderImportState(st);
    };
    if (els.btnStart) els.btnStart.addEventListener("click", startPortal);
    if (els.btnPlaceholderStart) els.btnPlaceholderStart.addEventListener("click", startPortal);
    if (els.btnExtract) {
      els.btnExtract.addEventListener("click", async () => {
        const st = await shell().apiJson("/api/import/standard-life/extract", { method: "POST" });
        renderImportState(st);
        await loadOverview();
        if (window.HomeOfficeInsurance?.refresh) await window.HomeOfficeInsurance.refresh();
      });
    }
    if (els.btnClose) {
      els.btnClose.addEventListener("click", async () => {
        const st = await shell().apiJson("/api/import/standard-life/close", {
          method: "POST",
          body: JSON.stringify({ logout: true }),
        });
        renderImportState(st);
        await loadOverview();
      });
    }
    if (els.btnCancel) {
      els.btnCancel.addEventListener("click", async () => {
        const st = await shell().apiJson("/api/import/standard-life/cancel", { method: "POST" });
        renderImportState(st);
      });
    }

    initBrowserInput();
    loadOverview();
  }

  window.HomeOfficeStandardLife = {
    async onActivateOverview() {
      await loadOverview();
      renderOverview();
    },
    async onActivateImport() {
      await loadImportState();
      connectBrowserWebSocket();
    },
    async refresh() {
      await loadOverview();
      renderOverview();
    },
  };

  init();
})();

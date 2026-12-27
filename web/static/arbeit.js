/* Home-Office Arbeit · BMW AG (Übersicht, Altersteilzeit, Verträge & Gehaltsabrechnungen) */

(() => {
  "use strict";

  const CATEGORY_LABELS = {
    altersteilzeit: "Altersteilzeit",
    vertrag: "Verträge & Arbeitszeit",
    entgelt: "Entgelt & Beurteilung",
    gehaltsabrechnung: "Gehaltsabrechnungen",
    steuer_sv: "Steuer & SV",
  };

  const DOC_TYPE_LABELS = {
    atz_vertrag: "ATZ-Vertrag",
    atz_infoblatt: "ATZ-Informationsblatt",
    atz_rueckmeldung: "ATZ-Rückmeldung",
    atz_info: "ATZ-Info / Simulation",
    arbeitsvertrag: "Arbeitsvertrag",
    arbeitszeitaenderung: "Arbeitszeitänderung (35h)",
    versetzung: "Versetzung",
    jobrad_vertrag: "JobRad-Überlassungsvertrag",
    kuendigungsschutz: "Kündigungsschutz",
    ig_metall: "IG Metall",
    entgeltzusammensetzung: "Entgeltzusammensetzung",
    bav_avwl: "bAV / AVWL",
    beurteilung: "Beurteilung",
    sonderzahlung: "Sonderzahlung / Jubiläum",
    verdienstnachweis: "Verdienstnachweis",
    lohnsteuerbescheinigung: "Lohnsteuerbescheinigung",
    sv_meldebescheinigung: "SV-Meldebescheinigung",
  };

  const arbeitState = {
    overview: null,
    docsResp: null,
    selectedDocId: null,
    filterTimer: null,
  };

  const els = {
    // Nav badges
    navArbeitBmwBadge: document.getElementById("nav-arbeit-bmw-badge"),
    navBmwDocsCount: document.getElementById("nav-bmw-docs-count"),

    // Overview
    title: document.getElementById("bmw-overview-title"),
    subtitle: document.getElementById("bmw-overview-subtitle"),
    kpis: document.getElementById("bmw-overview-kpis"),
    atzWrap: document.getElementById("bmw-atz-wrap"),
    salaryWrap: document.getElementById("bmw-salary-history-wrap"),
    milestonesWrap: document.getElementById("bmw-milestones-wrap"),
    details: document.getElementById("bmw-details-body"),
    btnGoDocs: document.getElementById("btn-bmw-go-docs"),
    btnGoAtzDocs: document.getElementById("btn-bmw-go-atz-docs"),
    btnGoPayslips: document.getElementById("btn-bmw-go-payslips"),
    btnRefresh: document.getElementById("btn-bmw-refresh"),

    // Documents
    docsSubtitle: document.getElementById("bmw-docs-subtitle"),
    docsList: document.getElementById("bmw-docs-list"),
    docDetailTitle: document.getElementById("bmw-doc-detail-title"),
    docDetails: document.getElementById("bmw-doc-details-body"),
    docsSumShown: document.getElementById("bmw-docs-sum-shown"),
    docsSumImportant: document.getElementById("bmw-docs-sum-important"),
    docsSumTotal: document.getElementById("bmw-docs-sum-total"),
    filterQuery: document.getElementById("bmw-docs-filter-query"),
    filterCategory: document.getElementById("bmw-docs-filter-category"),
    filterImportant: document.getElementById("bmw-docs-filter-important"),
    btnFilterReset: document.getElementById("btn-bmw-docs-filter-reset"),
    btnDocsBack: document.getElementById("btn-bmw-docs-back"),
    btnDocsRescan: document.getElementById("btn-bmw-docs-rescan"),
  };

  function shell() {
    return window.HomeOfficeShell;
  }

  function fmtEur(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return new Intl.NumberFormat("de-DE", {
      style: "currency",
      currency: "EUR",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(Number(val));
  }

  function fmtSize(bytes) {
    if (bytes === null || bytes === undefined) return "–";
    const n = Number(bytes);
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function encodeRelpath(relpath) {
    return String(relpath || "")
      .replace(/\\/g, "/")
      .split("/")
      .filter(Boolean)
      .map((seg) => encodeURIComponent(seg))
      .join("/");
  }

  function pdfUrl(relpath) {
    if (!relpath) return null;
    return `/api/arbeit/bmw/file/${encodeRelpath(relpath)}`;
  }

  function updateNavBadges(data) {
    if (!data) return;
    if (els.navArbeitBmwBadge) {
      els.navArbeitBmwBadge.textContent = data.altersteilzeit?.active ? "ATZ" : "Aktiv";
    }
    if (els.navBmwDocsCount) {
      const imp = data.important_documents ?? data.important_count ?? 0;
      const tot = data.total_documents ?? data.total_count ?? 0;
      els.navBmwDocsCount.textContent = `${imp}/${tot}`;
    }
  }

  // ---------- API Loaders ----------

  async function loadOverview() {
    try {
      const data = await shell().apiJson("/api/arbeit/bmw");
      arbeitState.overview = data;
      updateNavBadges(data);
      renderOverview();
    } catch (err) {
      shell().setStatus("error", `BMW-Übersicht Fehler: ${err.message}`);
    }
  }

  async function loadDocuments() {
    try {
      const params = new URLSearchParams();
      if (els.filterImportant && els.filterImportant.checked) {
        params.set("important_only", "true");
      }
      if (els.filterCategory && els.filterCategory.value && els.filterCategory.value !== "all") {
        params.set("category", els.filterCategory.value);
      }
      if (els.filterQuery && els.filterQuery.value.trim()) {
        params.set("q", els.filterQuery.value.trim());
      }
      const qs = params.toString();
      const data = await shell().apiJson(`/api/arbeit/bmw/documents${qs ? `?${qs}` : ""}`);
      arbeitState.docsResp = data;
      updateNavBadges(data);
      renderDocumentsList();
    } catch (err) {
      shell().setStatus("error", `BMW-Dokumente Fehler: ${err.message}`);
    }
  }

  async function rescanDocuments() {
    try {
      shell().setStatus("working", "Scanne BMW-Ordner (nur wichtige Kategorien, read-only) …");
      const res = await shell().apiJson("/api/arbeit/bmw/documents/rescan", { method: "POST" });
      shell().setStatus(
        "ready",
        `BMW-Scan fertig: +${res.added} neu, ${res.updated} aktualisiert, ${res.skipped} unwichtige ignoriert (${res.important_count}/${res.total_count} wichtig)`
      );
      await loadOverview();
      await loadDocuments();
    } catch (err) {
      shell().setStatus("error", `BMW-Scan Fehler: ${err.message}`);
    }
  }

  async function saveDocMetadata(docId, patch) {
    try {
      const res = await shell().apiJson(`/api/arbeit/bmw/documents/${encodeURIComponent(docId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      shell().setStatus("ready", "BMW-Dokument-Metadaten gespeichert.");
      updateNavBadges(res);
      await loadDocuments();
      if (arbeitState.selectedDocId === docId) {
        renderSelectedDocDetail();
      }
    } catch (err) {
      shell().setStatus("error", `Speichern fehlgeschlagen: ${err.message}`);
    }
  }

  // ---------- Overview Rendering ----------

  function renderOverview() {
    const data = arbeitState.overview;
    if (!data) return;
    const esc = shell().escapeHtml;
    const fmtDate = shell().formatDate;

    const emp = data.employee || {};
    const job = data.employment || {};
    const atz = data.altersteilzeit || {};
    const pay = data.latest_payslip || {};
    const contact = data.contact || {};

    if (els.title) {
      els.title.textContent = `${data.name || "BMW AG"} · ${data.status || "Aktiv"}`;
    }
    if (els.subtitle) {
      els.subtitle.textContent =
        `Personalnr. ${emp.personnel_number || "–"} · ${job.era_group || "–"} · ` +
        `${job.department_code || "–"} · Stand ${fmtDate(data.as_of_date)}`;
    }

    if (els.kpis) {
      els.kpis.innerHTML = `
        <div class="kpi-card">
          <span class="kpi-label">Altersteilzeit (Blockmodell)</span>
          <strong class="kpi-value">Arbeitsphase</strong>
          <span class="kpi-sub">Arbeit: ${fmtDate(atz.work_phase_start)} – ${fmtDate(atz.work_phase_end)}<br/>Freizeit: ${fmtDate(atz.release_phase_start)} – ${fmtDate(atz.release_phase_end)}</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Akt. Monatsentgelt (${esc(pay.period_label || "–")})</span>
          <strong class="kpi-value">${fmtEur(pay.total_gross_eur)}</strong>
          <span class="kpi-sub">50 % ATZ: ${fmtEur(pay.paid_monthly_gross_eur)} + Aufst.: ${fmtEur(pay.atz_topup_eur)}<br/>Vollzeit-Basis (35h): ${fmtEur(pay.full_monthly_gross_eur)}</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Gesetzl. Netto (${esc(pay.period_label || "–")})</span>
          <strong class="kpi-value">${fmtEur(pay.statutory_net_eur)}</strong>
          <span class="kpi-sub">YTD Netto: ${fmtEur(pay.ytd_net_eur)} · YTD Brutto: ${fmtEur(pay.ytd_gross_eur)}<br/>Letzte Auszahlung (${esc(pay.last_documented_payout_period || "–")}): ${fmtEur(pay.last_documented_payout_eur)}</span>
        </div>
        <div class="kpi-card">
          <span class="kpi-label">Resturlaub &amp; Austritt</span>
          <strong class="kpi-value">${pay.vacation_remaining_days ?? "–"} Tage</strong>
          <span class="kpi-sub">Urlaubs-Stichtag ATZ: ${fmtDate(atz.work_phase_end)}<br/>Austritt: ${fmtDate(job.exit_date)} · Rente: ${fmtDate(atz.retirement_start)}</span>
        </div>
      `;
    }

    if (els.atzWrap) {
      const atzPdf = pdfUrl(atz.contract_pdf_relpath);
      const rulesHtml = (atz.rules || [])
        .map((r) => `<li>${esc(r)}</li>`)
        .join("");
      els.atzWrap.innerHTML = `
        <div class="detail-card">
          <div class="detail-grid">
            <div class="detail-row"><span>Vertragsdatum</span><strong>${fmtDate(atz.contract_date)}</strong></div>
            <div class="detail-row"><span>Modell / Laufzeit</span><strong>${esc(atz.model || "–")}</strong></div>
            <div class="detail-row"><span>Reduzierte Arbeitszeit</span><strong>${atz.reduced_weekly_hours ?? "–"} h/Woche (§ 6 AtzG)</strong></div>
            <div class="detail-row"><span>Arbeitsphase (${atz.work_phase_months || 36} Mon.)</span><strong>${fmtDate(atz.work_phase_start)} – ${fmtDate(atz.work_phase_end)}</strong></div>
            <div class="detail-row"><span>Freizeitphase (${atz.release_phase_months || 36} Mon.)</span><strong>${fmtDate(atz.release_phase_start)} – ${fmtDate(atz.release_phase_end)}</strong></div>
            <div class="detail-row"><span>ATZ-Vertragsbasis (2024)</span><strong>${fmtEur(atz.contract_base_gross_eur)} → 50 %: ${fmtEur(atz.contract_half_gross_eur)}</strong></div>
          </div>
          ${rulesHtml ? `<ul class="bullet-list" style="margin-top:10px;">${rulesHtml}</ul>` : ""}
          ${atzPdf ? `<div style="margin-top:10px;"><a class="btn btn-secondary btn-sm" href="${atzPdf}" target="_blank" rel="noopener">📄 Altersteilzeitvertrag öffnen</a></div>` : ""}
        </div>
      `;
    }

    if (els.salaryWrap) {
      const rows = (data.salary_history || [])
        .map((row) => {
          const url = pdfUrl(row.pdf_relpath);
          const linkHtml = url
            ? `<a href="${url}" target="_blank" rel="noopener" class="table-link">PDF</a>`
            : "–";
          return `
            <tr>
              <td>${fmtDate(row.effective_from)}</td>
              <td><strong>${esc(row.event || "–")}</strong><div class="cell-sub">${esc(row.notes || "")}</div></td>
              <td>${row.weekly_hours ? `${row.weekly_hours} h` : "–"}</td>
              <td class="num">${fmtEur(row.full_gross_eur)}</td>
              <td class="num">${row.atz_paid_gross_eur ? fmtEur(row.atz_paid_gross_eur) : "–"}</td>
              <td class="num">${row.atz_topup_eur ? fmtEur(row.atz_topup_eur) : "–"}</td>
              <td>${linkHtml}</td>
            </tr>
          `;
        })
        .join("");

      els.salaryWrap.innerHTML = `
        <div class="table-wrap">
          <table class="data-table">
            <thead>
              <tr>
                <th>Ab</th>
                <th>Anlass / Nachweis</th>
                <th>Std.</th>
                <th class="num">Voll-Brutto</th>
                <th class="num">ATZ 50 %</th>
                <th class="num">ATZ Aufst.</th>
                <th>Beleg</th>
              </tr>
            </thead>
            <tbody>${rows || '<tr><td colspan="7">Keine Einträge</td></tr>'}</tbody>
          </table>
        </div>
      `;
    }

    if (els.milestonesWrap) {
      const items = (data.milestones || [])
        .map((m) => {
          const badge =
            m.status === "active"
              ? '<span class="pill pill-ok">Aktiv</span>'
              : m.status === "upcoming"
                ? '<span class="pill pill-warn">Geplant</span>'
                : '<span class="pill">Erledigt</span>';
          return `
            <div class="detail-row">
              <span>${fmtDate(m.date)} · ${badge}</span>
              <div><strong>${esc(m.label || "")}</strong><div class="cell-sub">${esc(m.detail || "")}</div></div>
            </div>
          `;
        })
        .join("");
      els.milestonesWrap.innerHTML = `<div class="detail-card"><div class="detail-grid">${items}</div></div>`;
    }

    if (els.details) {
      const latestPdf = pdfUrl(pay.pdf_relpath);
      els.details.innerHTML = `
        <div class="detail-section">
          <h3>Mitarbeiter &amp; Stammdaten</h3>
          <div class="detail-grid">
            <div class="detail-row"><span>Name</span><strong>${esc(emp.name || "–")}</strong></div>
            <div class="detail-row"><span>Personalnummer</span><strong>${esc(emp.personnel_number || "–")}</strong></div>
            <div class="detail-row"><span>Steuer-ID / Klasse</span><strong>${esc(emp.tax_id || "–")} · Kl. ${esc(emp.tax_class || "–")}</strong></div>
            <div class="detail-row"><span>RV-Nummer</span><strong>${esc(emp.rv_number || "–")}</strong></div>
            <div class="detail-row"><span>Krankenkasse</span><strong>${esc(emp.health_insurance || "–")}</strong></div>
            <div class="detail-row"><span>Auszahlungskonto</span><strong>${esc(emp.payout_iban || "–")}</strong></div>
          </div>
        </div>

        <div class="detail-section">
          <h3>Arbeitsverhältnis</h3>
          <div class="detail-grid">
            <div class="detail-row"><span>Eintritt</span><strong>${fmtDate(job.entry_date)}</strong></div>
            <div class="detail-row"><span>Austritt (ATZ-Ende)</span><strong>${fmtDate(job.exit_date)}</strong></div>
            <div class="detail-row"><span>Funktion</span><strong>${esc(job.role_title || "–")}</strong></div>
            <div class="detail-row"><span>Kurzzeichen</span><strong>${esc(job.department_code || "–")}</strong></div>
            <div class="detail-row"><span>Verlauf Bereiche</span><strong>${esc(job.department_history || "–")}</strong></div>
            <div class="detail-row"><span>Kostenstelle</span><strong>${esc(job.cost_center || "–")}</strong></div>
            <div class="detail-row"><span>Tarif / ERA</span><strong>${esc(job.era_group || "–")} (${esc(job.tariff_agreement || "–")})</strong></div>
            <div class="detail-row"><span>Arbeitszeit</span><strong>${job.regular_weekly_hours ?? "–"} h/Woche (ab ${fmtDate(job.reduced_to_35h_date)}, vorher ${job.initial_weekly_hours ?? 40} h)</strong></div>
            <div class="detail-row"><span>IG Metall</span><strong>${esc(job.ig_metall_status || "–")}</strong></div>
          </div>
        </div>

        <div class="detail-section">
          <h3>Aktueller Verdienstnachweis (${esc(pay.period_label || "–")})</h3>
          <div class="detail-grid">
            <div class="detail-row"><span>Gesamtbrutto</span><strong>${fmtEur(pay.total_gross_eur)}</strong></div>
            <div class="detail-row"><span>Lohnsteuer</span><strong>${fmtEur(pay.tax_deduction_eur)}</strong></div>
            <div class="detail-row"><span>SV-Abzüge (RV/AV)</span><strong>${fmtEur(pay.sv_deduction_eur)}</strong></div>
            <div class="detail-row"><span>Gesetzl. Netto</span><strong>${fmtEur(pay.statutory_net_eur)}</strong></div>
            <div class="detail-row"><span>AG-Zuschuss KV / PV</span><strong>${fmtEur(pay.kv_subsidy_eur)} / ${fmtEur(pay.pv_subsidy_eur)}</strong></div>
            <div class="detail-row"><span>Urlaub 2026</span><strong>${pay.vacation_taken_days ?? "–"} / ${pay.vacation_entitlement_days ?? "–"} genommen (${pay.vacation_remaining_days ?? "–"} Rest)</strong></div>
          </div>
          ${latestPdf ? `<div style="margin-top:8px;"><a class="btn btn-secondary btn-sm" href="${latestPdf}" target="_blank" rel="noopener">📄 Aktuellen Verdienstnachweis öffnen</a></div>` : ""}
        </div>

        <div class="detail-section">
          <h3>Kontakt &amp; Dokumentenordner</h3>
          <div class="detail-grid">
            <div class="detail-row"><span>HR Services</span><strong>${esc(contact.hr_services || "–")}</strong></div>
            <div class="detail-row"><span>HR E-Mail</span><strong>${esc(contact.hr_email || "–")}</strong></div>
            <div class="detail-row"><span>ATZ-Team</span><strong>${esc(contact.atz_team || "–")}</strong></div>
            <div class="detail-row"><span>Quellordner (read-only)</span><strong class="mono">${esc(data.source_root || "–")}</strong></div>
            <div class="detail-row"><span>Erfasste Dokumente</span><strong>${data.important_documents ?? 0} wichtig / ${data.total_documents ?? 0} gesamt</strong></div>
          </div>
        </div>
      `;
    }
  }

  // ---------- Documents Rendering ----------

  function renderDocumentsList() {
    const resp = arbeitState.docsResp;
    if (!resp) return;
    const esc = shell().escapeHtml;
    const fmtDate = shell().formatDate;
    const docs = resp.documents || [];

    if (els.docsSubtitle) {
      els.docsSubtitle.textContent = `Nur wichtige Kategorien (Verträge, Altersteilzeit, Entgelt, Gehaltsabr.) · Read-Only (${resp.source_root || ""})`;
    }
    if (els.docsSumShown) els.docsSumShown.textContent = String(resp.filtered_count ?? docs.length);
    if (els.docsSumImportant) els.docsSumImportant.textContent = String(resp.important_count ?? 0);
    if (els.docsSumTotal) els.docsSumTotal.textContent = String(resp.total_count ?? 0);

    if (!els.docsList) return;
    if (!docs.length) {
      els.docsList.innerHTML =
        '<div class="empty-state">Keine Dokumente für den aktuellen Filter gefunden.</div>';
      arbeitState.selectedDocId = null;
      renderSelectedDocDetail();
      return;
    }

    if (!arbeitState.selectedDocId || !docs.some((d) => d.doc_id === arbeitState.selectedDocId)) {
      arbeitState.selectedDocId = docs[0].doc_id;
    }

    els.docsList.innerHTML = docs
      .map((d) => {
        const active = d.doc_id === arbeitState.selectedDocId ? " is-selected" : "";
        const catLabel = CATEGORY_LABELS[d.category] || d.category || "Sonstiges";
        const star = d.important ? '<span class="pill pill-ok">★ Wichtig</span>' : "";
        const missing = d.exists === false ? '<span class="pill pill-warn">Fehlt</span>' : "";
        return `
          <button type="button" class="list-row${active}" data-bmw-doc-id="${esc(d.doc_id)}">
            <div class="list-row-main">
              <div class="list-row-title">${esc(d.title || d.filename)}</div>
              <div class="list-row-sub">
                <span>${fmtDate(d.doc_date)}</span>
                <span>·</span>
                <span>${esc(catLabel)}</span>
                <span>·</span>
                <span>${esc(d.relpath || d.filename)}</span>
              </div>
            </div>
            <div class="list-row-right">
              ${star}
              ${missing}
              <span class="list-row-meta">${d.pages ? `${d.pages} S.` : fmtSize(d.file_size)}</span>
            </div>
          </button>
        `;
      })
      .join("");

    els.docsList.querySelectorAll("[data-bmw-doc-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        arbeitState.selectedDocId = btn.getAttribute("data-bmw-doc-id");
        renderDocumentsList();
      });
    });

    renderSelectedDocDetail();
  }

  function renderSelectedDocDetail() {
    if (!els.docDetails) return;
    const docs = arbeitState.docsResp?.documents || [];
    const doc = docs.find((d) => d.doc_id === arbeitState.selectedDocId);
    if (!doc) {
      if (els.docDetailTitle) els.docDetailTitle.textContent = "Dokument-Details";
      els.docDetails.innerHTML = '<div class="empty-state">Kein Dokument ausgewählt.</div>';
      return;
    }

    const esc = shell().escapeHtml;
    const fmtDate = shell().formatDate;
    if (els.docDetailTitle) {
      els.docDetailTitle.textContent = doc.title || doc.filename;
    }

    const catOptions = Object.entries(CATEGORY_LABELS)
      .map(([k, label]) => `<option value="${esc(k)}"${doc.category === k ? " selected" : ""}>${esc(label)}</option>`)
      .join("");

    const previewHtml =
      doc.exists && doc.api_url && String(doc.filename || "").toLowerCase().endsWith(".pdf")
        ? `
          <div class="detail-section">
            <div class="overview-section-head">
              <h3>PDF-Vorschau (schreibgeschützt)</h3>
              <a class="btn btn-primary btn-sm" href="${doc.api_url}" target="_blank" rel="noopener">↗ In neuem Tab öffnen</a>
            </div>
            <iframe class="pdf-preview-frame" src="${doc.api_url}" title="${esc(doc.filename)}" style="width:100%;height:460px;border:1px solid var(--border);border-radius:8px;background:#fff;"></iframe>
          </div>
        `
        : "";

    els.docDetails.innerHTML = `
      <div class="detail-section">
        <div class="detail-grid">
          <div class="detail-row"><span>Datum</span><strong>${fmtDate(doc.doc_date)}</strong></div>
          <div class="detail-row"><span>Kategorie</span><strong>${esc(CATEGORY_LABELS[doc.category] || doc.category || "–")}</strong></div>
          <div class="detail-row"><span>Dokumenttyp</span><strong>${esc(DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type || "–")}</strong></div>
          <div class="detail-row"><span>Datei</span><strong class="mono">${esc(doc.relpath || doc.filename)}</strong></div>
          <div class="detail-row"><span>Größe / Seiten</span><strong>${fmtSize(doc.file_size)} · ${doc.pages ? `${doc.pages} Seiten` : "–"}</strong></div>
          <div class="detail-row"><span>Zusammenfassung</span><strong>${esc(doc.summary || "–")}</strong></div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Metadaten bearbeiten (nur lokal in data/arbeit/)</h3>
        <form id="bmw-doc-meta-form" class="meta-form">
          <label class="checkbox-label">
            <input type="checkbox" id="bmw-meta-important"${doc.important ? " checked" : ""} />
            <span>Als wichtig markieren</span>
          </label>
          <div class="form-row">
            <label for="bmw-meta-category">Kategorie</label>
            <select id="bmw-meta-category">${catOptions}</select>
          </div>
          <div class="form-row">
            <label for="bmw-meta-title">Titel</label>
            <input type="text" id="bmw-meta-title" value="${esc(doc.title || "")}" />
          </div>
          <div class="form-row">
            <label for="bmw-meta-notes">Notizen</label>
            <textarea id="bmw-meta-notes" rows="2">${esc(doc.notes || "")}</textarea>
          </div>
          <div class="btn-row-compact">
            <button type="submit" class="btn btn-primary btn-sm">Speichern</button>
          </div>
        </form>
      </div>

      ${previewHtml}
    `;

    const form = document.getElementById("bmw-doc-meta-form");
    if (form) {
      form.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const patch = {
          important: Boolean(document.getElementById("bmw-meta-important")?.checked),
          category: document.getElementById("bmw-meta-category")?.value || doc.category,
          title: document.getElementById("bmw-meta-title")?.value || doc.title,
          notes: document.getElementById("bmw-meta-notes")?.value ?? "",
        };
        saveDocMetadata(doc.doc_id, patch);
      });
    }
  }

  // ---------- Event Wiring ----------

  function openDocsWithCategory(cat) {
    if (els.filterCategory) els.filterCategory.value = cat || "all";
    if (els.filterImportant) els.filterImportant.checked = cat !== "gehaltsabrechnung";
    shell().switchView("bmw-dokumente");
  }

  function init() {
    if (els.btnGoDocs) els.btnGoDocs.addEventListener("click", () => shell().switchView("bmw-dokumente"));
    if (els.btnGoAtzDocs) els.btnGoAtzDocs.addEventListener("click", () => openDocsWithCategory("altersteilzeit"));
    if (els.btnGoPayslips) els.btnGoPayslips.addEventListener("click", () => openDocsWithCategory("gehaltsabrechnung"));
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", loadOverview);

    if (els.btnDocsBack) els.btnDocsBack.addEventListener("click", () => shell().switchView("arbeit-bmw"));
    if (els.btnDocsRescan) els.btnDocsRescan.addEventListener("click", rescanDocuments);

    if (els.filterImportant) els.filterImportant.addEventListener("change", loadDocuments);
    if (els.filterCategory) els.filterCategory.addEventListener("change", loadDocuments);
    if (els.filterQuery) {
      els.filterQuery.addEventListener("input", () => {
        clearTimeout(arbeitState.filterTimer);
        arbeitState.filterTimer = setTimeout(loadDocuments, 180);
      });
    }
    if (els.btnFilterReset) {
      els.btnFilterReset.addEventListener("click", () => {
        if (els.filterQuery) els.filterQuery.value = "";
        if (els.filterCategory) els.filterCategory.value = "all";
        if (els.filterImportant) els.filterImportant.checked = true;
        loadDocuments();
      });
    }

    loadOverview();
  }

  window.HomeOfficeArbeit = {
    onActivateOverview() {
      loadOverview();
    },
    onActivateDocs() {
      loadDocuments();
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();

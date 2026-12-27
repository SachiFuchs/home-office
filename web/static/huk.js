/* Home-Office Versicherungen · HUK24 KFZ (Übersicht, Dokumente & Update) */

(() => {
  "use strict";

  const CATEGORY_LABELS = {
    beitragsrechnung: "Beitragsrechnung",
    vertrag: "Vertrag / Police",
    bedingungen: "Bedingungen",
    telematik: "Telematik",
    korrespondenz: "Korrespondenz",
    altvertrag: "Altvertrag (HUK-COBURG)",
    sonstiges: "Sonstiges",
  };

  const DOC_TYPE_LABELS = {
    beitragsrechnung: "Beitragsrechnung",
    versicherungsschein: "Versicherungsschein / Nachtrag",
    telematik_bedingungen: "Telematik-Bedingungen",
    screenshot: "App-Screenshot",
    brief: "Schreiben / Brief",
    sonstiges: "Sonstiges",
  };

  const hukState = {
    overview: null,
    docsResp: null,
    selectedDocId: null,
    lastRescan: null,
    filterTimer: null,
  };

  const els = {
    // Nav badges
    navHukBadge: document.getElementById("nav-huk-badge"),
    navHukDocsCount: document.getElementById("nav-huk-docs-count"),

    // Overview
    title: document.getElementById("huk-overview-title"),
    subtitle: document.getElementById("huk-overview-subtitle"),
    kpis: document.getElementById("huk-overview-kpis"),
    historySubtitle: document.getElementById("huk-history-subtitle"),
    historyWrap: document.getElementById("huk-history-wrap"),
    details: document.getElementById("huk-details-body"),
    btnGoDocs: document.getElementById("btn-huk-go-docs"),
    btnGoUpdate: document.getElementById("btn-huk-go-update"),
    btnRefresh: document.getElementById("btn-huk-refresh"),

    // Documents
    docsSubtitle: document.getElementById("huk-docs-subtitle"),
    docsList: document.getElementById("huk-docs-list"),
    docDetailTitle: document.getElementById("huk-doc-detail-title"),
    docDetails: document.getElementById("huk-doc-details-body"),
    docsSumShown: document.getElementById("huk-docs-sum-shown"),
    docsSumImportant: document.getElementById("huk-docs-sum-important"),
    docsSumTotal: document.getElementById("huk-docs-sum-total"),
    filterQuery: document.getElementById("huk-docs-filter-query"),
    filterCategory: document.getElementById("huk-docs-filter-category"),
    filterImportant: document.getElementById("huk-docs-filter-important"),
    btnFilterReset: document.getElementById("btn-huk-docs-filter-reset"),
    btnDocsBack: document.getElementById("btn-huk-docs-back"),
    btnDocsRescan: document.getElementById("btn-huk-docs-rescan"),

    // Update
    updateBody: document.getElementById("huk-update-body"),
    updateDetails: document.getElementById("huk-update-details-body"),
    btnUpdateBack: document.getElementById("btn-huk-update-back"),
    btnUpdateRescan: document.getElementById("btn-huk-update-rescan"),
  };

  function shell() {
    return window.HomeOfficeShell;
  }

  function formatSize(bytes) {
    if (bytes === null || bytes === undefined) return "–";
    const n = Number(bytes);
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
    return `${(n / (1024 * 1024)).toFixed(2)} MB`;
  }

  function formatKm(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return `${new Intl.NumberFormat("de-DE").format(Number(val))} km`;
  }

  function updateNavBadges(data) {
    if (!data) return;
    const contract = data.contract || {};
    if (els.navHukBadge) {
      const annual = Number(contract.annual_contribution_eur);
      if (!Number.isNaN(annual) && annual > 0) {
        els.navHukBadge.textContent = `${Math.round(annual)} €`;
      } else {
        els.navHukBadge.textContent = "KFZ";
      }
    }
    if (els.navHukDocsCount) {
      const imp = data.important_documents ?? data.important_count ?? 0;
      const tot = data.total_documents ?? data.total_count ?? 0;
      els.navHukDocsCount.textContent = `${imp}/${tot}`;
    }
  }

  // ---------- API Loaders ----------

  async function loadOverview() {
    try {
      const data = await shell().apiJson("/api/versicherungen/huk");
      hukState.overview = data;
      updateNavBadges(data);
      renderOverview();
      renderUpdateView();
    } catch (err) {
      shell().setStatus("error", `HUK24-Übersicht Fehler: ${err.message}`);
    }
  }

  async function loadDocuments() {
    try {
      const params = new URLSearchParams();
      if (els.filterImportant && els.filterImportant.checked) {
        params.set("important_only", "true");
      }
      const cat = els.filterCategory ? els.filterCategory.value : "all";
      if (cat && cat !== "all") params.set("category", cat);
      const q = els.filterQuery ? els.filterQuery.value.trim() : "";
      if (q) params.set("q", q);

      const qs = params.toString();
      const data = await shell().apiJson(`/api/versicherungen/huk/documents${qs ? `?${qs}` : ""}`);
      hukState.docsResp = data;
      updateNavBadges({
        contract: hukState.overview?.contract,
        important_count: data.important_count,
        total_count: data.total_count,
      });
      renderDocumentsList();
    } catch (err) {
      shell().setStatus("error", `HUK24-Dokumente Fehler: ${err.message}`);
    }
  }

  async function rescanDocuments() {
    try {
      shell().setStatus("working", "Scanne HUK24-Dokumentenordner (read-only) …");
      const res = await shell().apiJson("/api/versicherungen/huk/documents/rescan", { method: "POST" });
      hukState.lastRescan = res;
      shell().setStatus(
        "ready",
        `HUK24-Scan abgeschlossen: ${res.added} neu, ${res.updated} aktualisiert, ${res.total_count} gesamt`
      );
      await loadOverview();
      await loadDocuments();
    } catch (err) {
      shell().setStatus("error", `HUK24-Scan fehlgeschlagen: ${err.message}`);
    }
  }

  async function patchDocument(docId, patch) {
    try {
      const res = await shell().apiJson(`/api/versicherungen/huk/documents/${encodeURIComponent(docId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      shell().setStatus("ready", "HUK24-Dokument-Metadaten gespeichert");
      await loadDocuments();
      if (hukState.overview) {
        hukState.overview.important_documents = res.important_count;
        hukState.overview.total_documents = res.total_count;
        updateNavBadges(hukState.overview);
      }
      return res;
    } catch (err) {
      shell().setStatus("error", `Speichern fehlgeschlagen: ${err.message}`);
      return null;
    }
  }

  // ---------- Render: HUK24 Overview ----------

  function renderOverview() {
    const d = hukState.overview;
    if (!d || !els.kpis) return;
    const { escapeHtml, formatMoney, formatDate } = shell();
    const c = d.contract || {};
    const v = d.vehicle || {};
    const ph = d.policyholder || {};
    const contact = d.contact || {};
    const history = d.contribution_history || [];

    if (els.title) {
      els.title.textContent = `${d.name || "HUK24 (KFZ)"} · ${v.make || "BMW"} ${v.license_plate || ""}`.trim();
    }
    if (els.subtitle) {
      els.subtitle.textContent = `Vertrag ${c.policy_number || "–"} · ${c.tariff || "Classic"} · Stand ${formatDate(d.as_of_date)}`;
    }

    const monthlyEquiv =
      c.annual_contribution_eur !== null && c.annual_contribution_eur !== undefined
        ? Number(c.annual_contribution_eur) / 12
        : null;

    els.kpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Jahresbeitrag 2027</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(c.annual_contribution_eur ?? 0, "EUR", false))}</strong>
        <span class="kpi-sub">≈ ${monthlyEquiv !== null ? escapeHtml(formatMoney(monthlyEquiv, "EUR", false)) : "–"}/Mt. · Abbuchung ab ${escapeHtml(formatDate(c.next_debit_date))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Haftpflicht / Kasko</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(c.liability_contribution_eur ?? 0, "EUR", false))} / ${escapeHtml(formatMoney(c.kasko_contribution_eur ?? 0, "EUR", false))}</strong>
        <span class="kpi-sub">VK ${escapeHtml(formatMoney(c.vollkasko_deductible_eur ?? 500, "EUR", false))} SB · TK ${escapeHtml(formatMoney(c.teilkasko_deductible_eur ?? 150, "EUR", false))} SB</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">SF-Klassen (2027)</span>
        <strong class="kpi-value amount-pos">${escapeHtml(c.sf_liability_2027 || "–")} / ${escapeHtml(c.sf_kasko_2027 || "–")}</strong>
        <span class="kpi-sub">HP (erw. 2028: ${escapeHtml(c.sf_liability_2028_expected || "–")}) · VK (erw. 2028: ${escapeHtml(c.sf_kasko_2028_expected || "–")})</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Telematik Plus Bonus</span>
        <strong class="kpi-value amount-pos">${escapeHtml(String(c.telematik_bonus_pct ?? "–"))} %</strong>
        <span class="kpi-sub">Fahrwert ${escapeHtml(String(c.telematik_score ?? "–"))}/100 (Stichtag ${escapeHtml(formatDate(c.telematik_score_date))})</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Fahrzeug &amp; Fahrleistung</span>
        <strong class="kpi-value">${escapeHtml(v.license_plate || "–")}</strong>
        <span class="kpi-sub">${escapeHtml(v.make || "BMW")} · EZ ${escapeHtml(v.first_registration || "–")} · ${escapeHtml(formatKm(v.annual_mileage_km))}/Jahr</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Wichtige Dokumente</span>
        <strong class="kpi-value">${escapeHtml(String(d.important_documents ?? 0))} / ${escapeHtml(String(d.total_documents ?? 0))}</strong>
        <span class="kpi-sub">${d.source_exists ? "Ordner verbunden (read-only)" : "Ordner nicht gefunden"}</span>
      </div>
    `;

    if (els.historySubtitle) {
      els.historySubtitle.textContent = `${history.length} Stände · inkl. Wechsel von HUK-COBURG zu HUK24`;
    }

    if (els.historyWrap) {
      if (!history.length) {
        els.historyWrap.innerHTML = `<div class="empty-state">Keine Beitragshistorie hinterlegt.</div>`;
      } else {
        const rows = history
          .map((item) => {
            const pdfLink = item.pdf_filename
              ? ` <a href="/api/versicherungen/huk/file/${encodeURIComponent(item.pdf_filename)}" target="_blank" rel="noopener" class="account-link-btn" style="margin-left:6px;">PDF ↗</a>`
              : "";
            const telematikTxt =
              item.telematik_bonus_pct !== null && item.telematik_bonus_pct !== undefined
                ? `${item.telematik_bonus_pct} % (${item.telematik_score}/100)`
                : "–";
            const noteHtml = item.notes
              ? `<div class="acc-name-sub" style="margin-top:2px;">${escapeHtml(item.notes)}</div>`
              : "";
            return `
              <tr>
                <td>
                  <strong>${escapeHtml(String(item.year))} · ${escapeHtml(item.provider_label || "HUK24")}</strong>${pdfLink}
                  <div class="acc-name-sub">Beleg ${escapeHtml(formatDate(item.doc_date))} · Nr. ${escapeHtml(item.policy_number || "–")}</div>
                  ${noteHtml}
                </td>
                <td class="col-right"><strong>${escapeHtml(formatMoney(item.annual_contribution_eur, "EUR", false))}</strong></td>
                <td class="col-right">${escapeHtml(formatMoney(item.liability_eur, "EUR", false))}<div class="acc-name-sub">${escapeHtml(item.sf_liability || "–")}</div></td>
                <td class="col-right">${escapeHtml(formatMoney(item.kasko_eur, "EUR", false))}<div class="acc-name-sub">${escapeHtml(item.sf_kasko || "–")}</div></td>
                <td class="col-right">${escapeHtml(telematikTxt)}<div class="acc-name-sub">${escapeHtml(formatKm(item.annual_mileage_km))}</div></td>
              </tr>
            `;
          })
          .join("");

        els.historyWrap.innerHTML = `
          <table class="accounts-table">
            <thead>
              <tr>
                <th>Versicherungsjahr / Beleg</th>
                <th class="col-right">Jahresbeitrag</th>
                <th class="col-right">Haftpflicht</th>
                <th class="col-right">Kasko</th>
                <th class="col-right">Telematik / km</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        `;
      }
    }

    if (els.details) {
      const notInsuredList = (c.not_insured || []).join(", ");
      els.details.innerHTML = `
        <div class="detail-hero">
          <div>
            <div class="detail-amount">${escapeHtml(formatMoney(c.annual_contribution_eur ?? 0, "EUR", false))}/Jahr</div>
            <div class="detail-counterparty-title">${escapeHtml(d.full_name || "HUK24 AG")}</div>
            <div class="subtitle">Vertrag ${escapeHtml(c.policy_number || "–")} · ${escapeHtml(v.make || "BMW")} ${escapeHtml(v.license_plate || "")}</div>
          </div>
          <div><span class="pill pill-ok">${escapeHtml(d.status || "Aktiv")}</span></div>
        </div>

        <div class="detail-section">
          <h3>Vertrag &amp; Zahlung</h3>
          <div class="kv-grid">
            <div class="kv-key">Versicherungsnr.</div><div class="kv-val"><code>${escapeHtml(c.policy_number || "–")}</code></div>
            <div class="kv-key">Vorvertrag</div><div class="kv-val">${escapeHtml(c.previous_policy_number || "–")}</div>
            <div class="kv-key">Tarif</div><div class="kv-val">${escapeHtml(c.tariff || "–")}</div>
            <div class="kv-key">Versicherungsnehmer</div><div class="kv-val">${escapeHtml(ph.name || "–")} (${escapeHtml(ph.address || "–")})</div>
            <div class="kv-key">E-Mail im Vertrag</div><div class="kv-val"><code>${escapeHtml(ph.email || "–")}</code></div>
            <div class="kv-key">Haftpflicht</div><div class="kv-val">${escapeHtml(formatMoney(c.liability_contribution_eur, "EUR", false))} · ${escapeHtml(c.liability_coverage || "–")}</div>
            <div class="kv-key">Kasko (VK / TK)</div><div class="kv-val">${escapeHtml(formatMoney(c.kasko_contribution_eur, "EUR", false))} · VK ${escapeHtml(formatMoney(c.vollkasko_deductible_eur, "EUR", false))} SB / TK ${escapeHtml(formatMoney(c.teilkasko_deductible_eur, "EUR", false))} SB</div>
            <div class="kv-key">Versicherungsteuer</div><div class="kv-val">${escapeHtml(formatMoney(c.insurance_tax_eur, "EUR", false))} (19 %, im Jahresbeitrag enthalten)</div>
            <div class="kv-key">Zahlung</div><div class="kv-val">${escapeHtml(c.payment_interval || "Jährlich")} · ${escapeHtml(c.payment_method || "–")}</div>
            <div class="kv-key">SEPA-Mandat</div><div class="kv-val"><code>${escapeHtml(c.sepa_mandate_ref || "–")}</code> · Gläubiger-ID <code>${escapeHtml(c.sepa_creditor_id || "–")}</code></div>
            <div class="kv-key">Fahrerkreis</div><div class="kv-val">${escapeHtml(c.drivers || "–")} (mind. ${escapeHtml(String(c.min_driver_age || 25))} J.)</div>
            <div class="kv-key">Nicht versichert</div><div class="kv-val">${escapeHtml(notInsuredList || "–")}</div>
          </div>
        </div>

        <div class="detail-section">
          <h3>Versichertes Fahrzeug</h3>
          <div class="kv-grid">
            <div class="kv-key">Fahrzeug</div><div class="kv-val"><strong>${escapeHtml(v.type || "Pkw")} ${escapeHtml(v.make || "BMW")}</strong> · Kennzeichen <strong>${escapeHtml(v.license_plate || "–")}</strong></div>
            <div class="kv-key">Leistung / EZ</div><div class="kv-val">${escapeHtml(v.power || "–")} · Erstzulassung ${escapeHtml(v.first_registration || "–")}</div>
            <div class="kv-key">HSN / TSN</div><div class="kv-val"><code>${escapeHtml(v.hsn || "–")}</code> / <code>${escapeHtml(v.tsn || "–")}</code></div>
            <div class="kv-key">FIN (VIN)</div><div class="kv-val"><code>${escapeHtml(v.vin || "–")}</code></div>
            <div class="kv-key">Fahrleistung</div><div class="kv-val">${escapeHtml(formatKm(v.annual_mileage_km))}/Jahr (Stand ${escapeHtml(formatKm(v.mileage_reading_km))} am ${escapeHtml(formatDate(v.mileage_reading_date))})</div>
            <div class="kv-key">Stellplatz / Nutzung</div><div class="kv-val">${escapeHtml(v.parking || "–")} · ${escapeHtml(v.usage || "–")} · ${escapeHtml(v.financing || "–")}</div>
          </div>
        </div>

        <div class="detail-section">
          <h3>Kontakt &amp; Dokumentenordner</h3>
          <div class="kv-grid">
            <div class="kv-key">Versicherer</div><div class="kv-val">${escapeHtml(contact.institution || "HUK24 AG")} · ${escapeHtml(contact.address || "–")}</div>
            <div class="kv-key">Servicebereich</div><div class="kv-val"><a href="${escapeHtml(contact.portal_url || "https://www.huk24.de")}" target="_blank" rel="noopener">${escapeHtml(contact.portal_url || "https://www.huk24.de")}</a> · <a href="${escapeHtml(contact.claims_url || "https://www.huk24.de/schaden")}" target="_blank" rel="noopener">Schaden melden ↗</a></div>
            <div class="kv-key">Telematik (HDD)</div><div class="kv-val">${escapeHtml(contact.hdd_phone || "–")} · ${escapeHtml(contact.hdd_email || "–")}</div>
            <div class="kv-key">Dokumente (read-only)</div><div class="kv-val"><code>${escapeHtml(d.source_root || "–")}</code></div>
          </div>
          <div class="btn-row" style="margin-top:12px;">
            <button type="button" class="btn btn-primary btn-sm" id="btn-huk-det-docs">Wichtige Dokumente öffnen →</button>
            <button type="button" class="btn btn-secondary btn-sm" id="btn-huk-det-update">Update-Bereich</button>
          </div>
        </div>
      `;

      const btnD = document.getElementById("btn-huk-det-docs");
      const btnU = document.getElementById("btn-huk-det-update");
      if (btnD) btnD.addEventListener("click", () => shell().switchView("huk-dokumente"));
      if (btnU) btnU.addEventListener("click", () => shell().switchView("huk-update"));
    }
  }

  // ---------- Render: HUK24 Documents ----------

  function renderDocumentsList() {
    const resp = hukState.docsResp;
    if (!resp || !els.docsList) return;
    const { escapeHtml, formatDate } = shell();
    const docs = resp.documents || [];

    if (els.docsSubtitle) {
      els.docsSubtitle.textContent = `${resp.source_root} · ${resp.important_count} wichtig / ${resp.total_count} gesamt (read-only)`;
    }
    if (els.docsSumShown) els.docsSumShown.textContent = String(resp.filtered_count ?? docs.length);
    if (els.docsSumImportant) els.docsSumImportant.textContent = String(resp.important_count ?? 0);
    if (els.docsSumTotal) els.docsSumTotal.textContent = String(resp.total_count ?? 0);

    if (!docs.length) {
      els.docsList.innerHTML = `<div class="empty-state">Keine Dokumente für den aktuellen Filter gefunden.</div>`;
      if (els.docDetails) {
        els.docDetails.innerHTML = `<div class="empty-state">Wähle links ein Dokument aus oder deaktiviere „Nur wichtige“, um alle ${escapeHtml(String(resp.total_count ?? 0))} Dateien zu sehen.</div>`;
      }
      return;
    }

    if (!docs.some((d) => d.doc_id === hukState.selectedDocId)) {
      hukState.selectedDocId = docs[0].doc_id;
    }

    const rows = docs
      .map((doc) => {
        const selected = doc.doc_id === hukState.selectedDocId ? "selected" : "";
        const catLabel = CATEGORY_LABELS[doc.category] || doc.category || "Sonstiges";
        const typeLabel = DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type || "Dokument";
        const impPill = doc.important
          ? `<span class="pill pill-ok">★ Wichtig</span>`
          : `<span class="pill pill-muted">Archiv</span>`;
        const metaLine = [
          doc.doc_date ? formatDate(doc.doc_date) : "ohne Datum",
          catLabel,
          typeLabel,
          doc.pages ? `${doc.pages} S.` : null,
          formatSize(doc.file_size),
        ]
          .filter(Boolean)
          .join(" · ");

        return `
          <tr class="${selected}" data-huk-doc="${escapeHtml(doc.doc_id)}">
            <td>
              <div class="acc-name-main">${escapeHtml(doc.title || doc.filename)}</div>
              <div class="acc-name-sub">${escapeHtml(metaLine)}</div>
            </td>
            <td class="col-right">
              <div>${impPill}</div>
              <div class="acc-name-sub">${doc.exists ? "✓ Vorhanden" : "⚠ Fehlt"}</div>
            </td>
          </tr>
        `;
      })
      .join("");

    els.docsList.innerHTML = `
      <table class="accounts-table">
        <thead>
          <tr>
            <th>Dokument</th>
            <th class="col-right">Relevanz</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    `;

    els.docsList.querySelectorAll("tr[data-huk-doc]").forEach((row) => {
      row.addEventListener("click", () => {
        hukState.selectedDocId = row.getAttribute("data-huk-doc");
        els.docsList.querySelectorAll("tr[data-huk-doc]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-huk-doc") === hukState.selectedDocId);
        });
        const found = docs.find((d) => d.doc_id === hukState.selectedDocId);
        if (found) renderDocumentDetails(found);
      });
    });

    const active = docs.find((d) => d.doc_id === hukState.selectedDocId) || docs[0];
    if (active) renderDocumentDetails(active);
  }

  function renderDocumentDetails(doc) {
    if (!els.docDetails) return;
    const { escapeHtml, formatDate } = shell();
    if (els.docDetailTitle) els.docDetailTitle.textContent = doc.title || doc.filename;

    const catLabel = CATEGORY_LABELS[doc.category] || doc.category || "Sonstiges";
    const typeLabel = DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type || "Dokument";
    const lowerName = String(doc.filename || "").toLowerCase();
    const isPdf = lowerName.endsWith(".pdf");
    const isImage = lowerName.endsWith(".jpg") || lowerName.endsWith(".jpeg") || lowerName.endsWith(".png");

    let previewHtml = "";
    if (!doc.exists || !doc.api_url) {
      previewHtml = `<div class="placeholder-card"><p>Originaldatei wurde unter dem hinterlegten Pfad nicht gefunden.</p></div>`;
    } else if (doc.encrypted) {
      previewHtml = `
        <div class="placeholder-card">
          <h3>🔒 Passwortgeschütztes / nicht lesbares PDF</h3>
          <p>Diese Datei ist geschützt. Du kannst sie über „Original öffnen“ direkt herunterladen/öffnen.</p>
        </div>
      `;
    } else if (isPdf) {
      previewHtml = `
        <div class="detail-section">
          <h3>PDF-Vorschau (read-only)</h3>
          <iframe src="${escapeHtml(doc.api_url)}" title="${escapeHtml(doc.filename)}" style="width:100%;height:520px;border:1px solid var(--border);border-radius:8px;background:#fff;"></iframe>
        </div>
      `;
    } else if (isImage) {
      previewHtml = `
        <div class="detail-section">
          <h3>Bildvorschau (read-only)</h3>
          <img src="${escapeHtml(doc.api_url)}" alt="${escapeHtml(doc.filename)}" style="max-width:100%;max-height:520px;border:1px solid var(--border);border-radius:8px;background:#fff;" />
        </div>
      `;
    } else {
      previewHtml = `
        <div class="placeholder-card">
          <h3>Word-/Textdokument</h3>
          <p>Für <code>${escapeHtml(doc.filename)}</code> ist keine Browser-Vorschau verfügbar. Nutze „Original öffnen“.</p>
        </div>
      `;
    }

    els.docDetails.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-counterparty-title">${escapeHtml(doc.title || doc.filename)}</div>
          <div class="subtitle">${escapeHtml(catLabel)} · ${escapeHtml(typeLabel)} · ${escapeHtml(doc.doc_date ? formatDate(doc.doc_date) : "ohne Datum")}</div>
        </div>
        <div>
          <button type="button" class="btn ${doc.important ? "btn-primary" : "btn-secondary"} btn-sm" id="btn-huk-toggle-important">
            ${doc.important ? "★ Als wichtig markiert" : "☆ Als wichtig markieren"}
          </button>
        </div>
      </div>

      ${doc.summary ? `<div class="detail-section"><h3>Kurzinfo</h3><p>${escapeHtml(doc.summary)}</p></div>` : ""}

      <div class="detail-section">
        <h3>Meta-Informationen &amp; Link</h3>
        <div class="kv-grid">
          <div class="kv-key">Dateiname</div><div class="kv-val"><code>${escapeHtml(doc.filename)}</code></div>
          <div class="kv-key">Originalpfad</div><div class="kv-val"><code>${escapeHtml(doc.source_path || "–")}</code></div>
          <div class="kv-key">Vertragsnummer</div><div class="kv-val"><code>${escapeHtml(doc.policy_number || "668/186930-Z")}</code></div>
          <div class="kv-key">Größe / Seiten</div><div class="kv-val">${escapeHtml(formatSize(doc.file_size))}${doc.pages ? ` · ${doc.pages} Seiten` : ""}</div>
          <div class="kv-key">SHA-256</div><div class="kv-val"><code style="font-size:11px;">${escapeHtml((doc.sha256 || "").slice(0, 16))}…</code></div>
        </div>
        <div class="btn-row" style="margin-top:10px;">
          ${doc.exists && doc.api_url ? `<a class="btn btn-primary btn-sm" href="${escapeHtml(doc.api_url)}" target="_blank" rel="noopener">Original öffnen ↗</a>` : ""}
        </div>
      </div>

      <div class="detail-section">
        <h3>Eigene Notiz (nur lokal in Home-Office gespeichert)</h3>
        <textarea id="huk-doc-notes-input" rows="2" style="width:100%;margin-bottom:8px;" placeholder="Notiz zu diesem Dokument …">${escapeHtml(doc.notes || "")}</textarea>
        <div class="btn-row">
          <button type="button" class="btn btn-secondary btn-sm" id="btn-huk-save-notes">Notiz speichern</button>
        </div>
      </div>

      ${previewHtml}
    `;

    const btnImp = document.getElementById("btn-huk-toggle-important");
    if (btnImp) {
      btnImp.addEventListener("click", () => {
        patchDocument(doc.doc_id, { important: !doc.important });
      });
    }
    const btnNotes = document.getElementById("btn-huk-save-notes");
    if (btnNotes) {
      btnNotes.addEventListener("click", () => {
        const input = document.getElementById("huk-doc-notes-input");
        patchDocument(doc.doc_id, { notes: input ? input.value : "" });
      });
    }
  }

  // ---------- Render: HUK24 Update ----------

  function renderUpdateView() {
    const d = hukState.overview;
    if (!els.updateBody) return;
    const { escapeHtml, formatDateTime } = shell();
    const planned = (d && d.planned_updates) || [];

    const cards = planned
      .map((item) => {
        const isReady = String(item.status || "").toLowerCase().includes("verfügbar");
        const pill = isReady
          ? `<span class="pill pill-ok">${escapeHtml(item.status)}</span>`
          : `<span class="pill pill-muted">${escapeHtml(item.status || "Geplant")}</span>`;
        return `
          <div class="placeholder-card" style="margin-bottom:12px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
              <h3 style="margin:0;">${escapeHtml(item.title)}</h3>
              ${pill}
            </div>
            <p style="margin-top:8px;">${escapeHtml(item.description)}</p>
          </div>
        `;
      })
      .join("");

    els.updateBody.innerHTML = `
      <div class="overview-section">
        <div class="overview-section-head">
          <h3>Update-Funktionen für HUK24 (KFZ)</h3>
          <span class="subtitle">Weitere Automatisierungen folgen später</span>
        </div>
        ${cards || `<div class="placeholder-card"><h3>Update folgt später</h3><p>Hier werden künftig Funktionen zum Aktualisieren von Beitragsrechnungen und Telematik-Werten ergänzt.</p></div>`}
      </div>
    `;

    if (els.updateDetails) {
      const scan = hukState.lastRescan;
      const scanHtml = scan
        ? `
          <div class="kv-grid">
            <div class="kv-key">Letzter Scan</div><div class="kv-val">${escapeHtml(formatDateTime(scan.updated_at))}</div>
            <div class="kv-key">Neu erkannt</div><div class="kv-val">${escapeHtml(String(scan.added))}</div>
            <div class="kv-key">Aktualisiert</div><div class="kv-val">${escapeHtml(String(scan.updated))}</div>
            <div class="kv-key">Fehlend</div><div class="kv-val">${escapeHtml(String(scan.missing))}</div>
            <div class="kv-key">Gesamt / Wichtig</div><div class="kv-val">${escapeHtml(String(scan.total_count))} / ${escapeHtml(String(scan.important_count))}</div>
          </div>
        `
        : `<p class="subtitle">Noch kein manueller Ordner-Scan in dieser Sitzung gestartet. Nutze „↻ Ordner scannen“, um neue Dateien aus <code>${escapeHtml(d?.source_root || "D:\\Users\\Sachindra\\Documents\\Versicherungen\\HUK24")}</code> read-only aufzunehmen.</p>`;

      els.updateDetails.innerHTML = `
        <div class="detail-section">
          <h3>Dokumentenordner-Sync (Read-Only)</h3>
          ${scanHtml}
          <div class="btn-row" style="margin-top:12px;">
            <button type="button" class="btn btn-primary btn-sm" id="btn-huk-upd-det-rescan">↻ Ordner jetzt scannen</button>
            <button type="button" class="btn btn-secondary btn-sm" id="btn-huk-upd-det-docs">Zu den Dokumenten →</button>
          </div>
        </div>
        <div class="detail-section">
          <h3>Hinweis zum Datenschutz &amp; Schreibschutz</h3>
          <p class="subtitle">Originaldateien unter <code>${escapeHtml(d?.source_root || "D:\\Users\\Sachindra\\Documents\\Versicherungen\\HUK24")}</code> werden niemals verändert, umbenannt oder gelöscht. Alle Metadaten und Vertragsstände liegen ausschließlich unter <code>data/versicherungen/</code>.</p>
        </div>
      `;
      const btnR = document.getElementById("btn-huk-upd-det-rescan");
      const btnD = document.getElementById("btn-huk-upd-det-docs");
      if (btnR) btnR.addEventListener("click", rescanDocuments);
      if (btnD) btnD.addEventListener("click", () => shell().switchView("huk-dokumente"));
    }
  }

  // ---------- Event Wiring ----------

  function init() {
    if (els.btnGoDocs) els.btnGoDocs.addEventListener("click", () => shell().switchView("huk-dokumente"));
    if (els.btnGoUpdate) els.btnGoUpdate.addEventListener("click", () => shell().switchView("huk-update"));
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", loadOverview);

    if (els.btnDocsBack) els.btnDocsBack.addEventListener("click", () => shell().switchView("ins-huk"));
    if (els.btnDocsRescan) els.btnDocsRescan.addEventListener("click", rescanDocuments);
    if (els.btnUpdateBack) els.btnUpdateBack.addEventListener("click", () => shell().switchView("ins-huk"));
    if (els.btnUpdateRescan) els.btnUpdateRescan.addEventListener("click", rescanDocuments);

    if (els.filterImportant) els.filterImportant.addEventListener("change", loadDocuments);
    if (els.filterCategory) els.filterCategory.addEventListener("change", loadDocuments);
    if (els.filterQuery) {
      els.filterQuery.addEventListener("input", () => {
        clearTimeout(hukState.filterTimer);
        hukState.filterTimer = setTimeout(loadDocuments, 180);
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

  window.HomeOfficeHuk = {
    onActivateOverview() {
      loadOverview();
    },
    onActivateDocs() {
      loadDocuments();
    },
    onActivateUpdate() {
      if (!hukState.overview) {
        loadOverview();
      } else {
        renderUpdateView();
      }
    },
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();

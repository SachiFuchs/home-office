/* Home-Office Banken · ING Baufinanzierung (Übersicht, Dokumente & Update) */

(() => {
  "use strict";

  const CATEGORY_LABELS = {
    vertrag: "Vertrag",
    grundschuld: "Grundschuld",
    antrag: "Antrag / Bonität",
    objekt: "Objektunterlagen",
    altdarlehen: "Alt-Darlehen (VoBa)",
    duplikat: "Duplikat / Portal-PDF",
    sonstiges: "Sonstiges",
  };

  const DOC_TYPE_LABELS = {
    darlehensvertrag: "Darlehensvertrag",
    esis: "ESIS-Merkblatt",
    zweckerklaerung: "Zweckerklärung",
    annahme: "Annahmeschreiben",
    grundschuld: "Grundschuldurkunde",
    rechnung: "Notarrechnung",
    anschreiben: "Anschreiben",
    entwurf: "Entwurf / Formular",
    scan: "Scan-Abschrift",
    portal_download: "Portal-Download",
    legitimation: "Legitimation",
    vermittlung: "Vermittlung (Interhyp)",
    einkommen: "Einkommensnachweis",
    altvertrag: "Alt-Darlehensvertrag",
    kontoauszug: "Kontoauszug",
    grundriss: "Grundriss",
    objektunterlage: "Objektunterlage",
    sonstiges: "Sonstiges",
  };

  const ingState = {
    overview: null,
    docsResp: null,
    selectedDocId: null,
    lastRescan: null,
    filterTimer: null,
  };

  const els = {
    // Nav badges
    navIngBadge: document.getElementById("nav-ing-badge"),
    navIngDocsCount: document.getElementById("nav-ing-docs-count"),

    // Overview
    title: document.getElementById("ing-overview-title"),
    subtitle: document.getElementById("ing-overview-subtitle"),
    kpis: document.getElementById("ing-overview-kpis"),
    paymentsSubtitle: document.getElementById("ing-payments-subtitle"),
    paymentsWrap: document.getElementById("ing-payments-wrap"),
    details: document.getElementById("ing-details-body"),
    btnGoDocs: document.getElementById("btn-ing-go-docs"),
    btnGoUpdate: document.getElementById("btn-ing-go-update"),
    btnRefresh: document.getElementById("btn-ing-refresh"),

    // Documents
    docsSubtitle: document.getElementById("ing-docs-subtitle"),
    docsList: document.getElementById("ing-docs-list"),
    docDetailTitle: document.getElementById("ing-doc-detail-title"),
    docDetails: document.getElementById("ing-doc-details-body"),
    docsSumShown: document.getElementById("ing-docs-sum-shown"),
    docsSumImportant: document.getElementById("ing-docs-sum-important"),
    docsSumTotal: document.getElementById("ing-docs-sum-total"),
    filterQuery: document.getElementById("ing-docs-filter-query"),
    filterCategory: document.getElementById("ing-docs-filter-category"),
    filterImportant: document.getElementById("ing-docs-filter-important"),
    btnFilterReset: document.getElementById("btn-ing-docs-filter-reset"),
    btnDocsBack: document.getElementById("btn-ing-docs-back"),
    btnDocsRescan: document.getElementById("btn-ing-docs-rescan"),

    // Update
    updateBody: document.getElementById("ing-update-body"),
    updateDetails: document.getElementById("ing-update-details-body"),
    btnUpdateBack: document.getElementById("btn-ing-update-back"),
    btnUpdateRescan: document.getElementById("btn-ing-update-rescan"),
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

  function formatPct(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return `${new Intl.NumberFormat("de-DE", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(val))} %`;
  }

  function updateNavBadges(data) {
    if (!data) return;
    const loan = data.loan || {};
    if (els.navIngBadge) {
      const bal = Number(loan.current_balance_eur);
      if (!Number.isNaN(bal) && bal !== 0) {
        const k = Math.round(Math.abs(bal) / 1000);
        els.navIngBadge.textContent = `-${k}k €`;
      } else {
        els.navIngBadge.textContent = "1";
      }
    }
    if (els.navIngDocsCount) {
      const imp = data.important_documents ?? data.important_count ?? 0;
      const tot = data.total_documents ?? data.total_count ?? 0;
      els.navIngDocsCount.textContent = `${imp}/${tot}`;
    }
  }

  // ---------- API Loaders ----------

  async function loadOverview() {
    try {
      const data = await shell().apiJson("/api/banks/ing");
      ingState.overview = data;
      updateNavBadges(data);
      renderOverview();
      renderUpdateView();
    } catch (err) {
      shell().setStatus("error", `ING-Übersicht Fehler: ${err.message}`);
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
      const data = await shell().apiJson(`/api/banks/ing/documents${qs ? `?${qs}` : ""}`);
      ingState.docsResp = data;
      updateNavBadges({
        loan: ingState.overview?.loan,
        important_count: data.important_count,
        total_count: data.total_count,
      });
      renderDocumentsList();
    } catch (err) {
      shell().setStatus("error", `ING-Dokumente Fehler: ${err.message}`);
    }
  }

  async function rescanDocuments() {
    try {
      shell().setStatus("working", "Scanne ING-Dokumentenordner (read-only) …");
      const res = await shell().apiJson("/api/banks/ing/documents/rescan", { method: "POST" });
      ingState.lastRescan = res;
      shell().setStatus(
        "ready",
        `ING-Scan abgeschlossen: ${res.added} neu, ${res.updated} aktualisiert, ${res.total_count} gesamt`
      );
      await loadOverview();
      await loadDocuments();
    } catch (err) {
      shell().setStatus("error", `ING-Scan fehlgeschlagen: ${err.message}`);
    }
  }

  async function patchDocument(docId, patch) {
    try {
      const res = await shell().apiJson(`/api/banks/ing/documents/${encodeURIComponent(docId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      });
      shell().setStatus("ready", "ING-Dokument-Metadaten gespeichert");
      await loadDocuments();
      if (ingState.overview) {
        ingState.overview.important_documents = res.important_count;
        ingState.overview.total_documents = res.total_count;
        updateNavBadges(ingState.overview);
      }
      return res;
    } catch (err) {
      shell().setStatus("error", `Speichern fehlgeschlagen: ${err.message}`);
      return null;
    }
  }

  // ---------- Render: ING Overview ----------

  function renderOverview() {
    const d = ingState.overview;
    if (!d || !els.kpis) return;
    const { escapeHtml, formatMoney, formatDate } = shell();
    const loan = d.loan || {};
    const prop = d.property || {};
    const contact = d.contact || {};
    const payments = d.recent_payments || [];

    if (els.title) els.title.textContent = `${d.name || "ING"} · ${d.account_name || "Baufinanzierung"}`;
    if (els.subtitle) {
      els.subtitle.textContent = `Darlehenskonto ${loan.account_number || "–"} · IBAN ${loan.iban || "–"} · Stand ${formatDate(d.as_of_date)}`;
    }

    const bal = Number(loan.current_balance_eur ?? 0);
    const orig = Number(loan.original_amount_eur ?? 77000);
    const repaid = Number(loan.repaid_amount_eur ?? Math.max(0, orig - Math.abs(bal)));
    const repaidPct = Number(loan.repaid_percent ?? (orig > 0 ? (repaid / orig) * 100 : 0));

    els.kpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Aktuelle Restschuld</span>
        <strong class="kpi-value amount-neg">${escapeHtml(formatMoney(bal, "EUR", false))}</strong>
        <span class="kpi-sub">Stand ${escapeHtml(formatDate(d.last_booking_date))} (Auszug ${escapeHtml(formatDate(d.as_of_date))})</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Monatliche Rate</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(loan.current_monthly_rate_eur, "EUR", false))}</strong>
        <span class="kpi-sub">${escapeHtml(formatPct(loan.current_repayment_pct))} Tilgung (urspr. ${escapeHtml(formatMoney(loan.initial_monthly_rate_eur, "EUR", false))})</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Sollzins (gebunden)</span>
        <strong class="kpi-value">${escapeHtml(formatPct(loan.nominal_interest_pct))}</strong>
        <span class="kpi-sub">Effektiv ${escapeHtml(formatPct(loan.effective_interest_pct))} · bis ${escapeHtml(formatDate(loan.fixed_rate_until))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Bereits getilgt</span>
        <strong class="kpi-value amount-pos">${escapeHtml(formatMoney(repaid, "EUR", false))}</strong>
        <span class="kpi-sub">${escapeHtml(formatPct(repaidPct))} von ${escapeHtml(formatMoney(orig, "EUR", false))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Restschuld 30.12.2029 (Prognose)</span>
        <strong class="kpi-value amount-neg">${escapeHtml(formatMoney(loan.projected_balance_at_fixed_end_eur, "EUR", false))}</strong>
        <span class="kpi-sub">bei ${escapeHtml(formatMoney(loan.current_monthly_rate_eur, "EUR", false))}/M ohne Sondertilgung</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Wichtige Dokumente</span>
        <strong class="kpi-value">${escapeHtml(String(d.important_documents ?? 0))} / ${escapeHtml(String(d.total_documents ?? 0))}</strong>
        <span class="kpi-sub">${d.source_exists ? "Ordner verbunden (read-only)" : "Ordner nicht gefunden"}</span>
      </div>
    `;

    if (els.paymentsSubtitle) {
      els.paymentsSubtitle.textContent = `12 Monate: Raten ${formatMoney(loan.last_12m_rates_eur, "EUR", false)} · Tilgung ${formatMoney(loan.last_12m_repayment_eur, "EUR", false)} · Zinsen ${formatMoney(loan.last_12m_interest_eur, "EUR", false)}`;
    }

    if (els.paymentsWrap) {
      if (!payments.length) {
        els.paymentsWrap.innerHTML = `<div class="empty-state">Keine Buchungen hinterlegt.</div>`;
      } else {
        const rows = payments
          .map(
            (p) => `
            <tr>
              <td><strong>${escapeHtml(formatDate(p.value_date || p.booking_date))}</strong><div class="acc-name-sub">Buchung: ${escapeHtml(formatDate(p.booking_date))}</div></td>
              <td class="col-right">${escapeHtml(formatMoney(p.rate_eur, "EUR", false))}</td>
              <td class="col-right amount-neg">${escapeHtml(formatMoney(-Math.abs(p.interest_eur), "EUR", false))}</td>
              <td class="col-right amount-pos">${escapeHtml(formatMoney(p.repayment_eur, "EUR", false))}</td>
              <td class="col-right"><strong>${escapeHtml(formatMoney(p.balance_after_eur, "EUR", false))}</strong></td>
            </tr>
          `
          )
          .join("");
        els.paymentsWrap.innerHTML = `
          <table class="accounts-table">
            <thead>
              <tr>
                <th>Wertstellung</th>
                <th class="col-right">Rate</th>
                <th class="col-right">Zinsen</th>
                <th class="col-right">Tilgung</th>
                <th class="col-right">Restschuld</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        `;
      }
    }

    if (els.details) {
      const borrowers = (d.borrowers || []).join(" & ");
      els.details.innerHTML = `
        <div class="detail-hero">
          <div>
            <div class="detail-amount amount-neg">${escapeHtml(formatMoney(bal, "EUR", false))}</div>
            <div class="detail-counterparty-title">${escapeHtml(d.full_name || "ING-DiBa AG")}</div>
            <div class="subtitle">IBAN ${escapeHtml(loan.iban || "–")} · Konto ${escapeHtml(loan.account_number || "–")}</div>
          </div>
          <div><span class="pill pill-ok">${escapeHtml(d.status || "Aktiv")}</span></div>
        </div>

        <div class="detail-section">
          <h3>Darlehens-Konditionen</h3>
          <div class="kv-grid">
            <div class="kv-key">Darlehensart</div><div class="kv-val">${escapeHtml(d.account_type || "–")}</div>
            <div class="kv-key">Vorgangsnummer</div><div class="kv-val"><code>${escapeHtml(loan.process_number || "–")}</code></div>
            <div class="kv-key">Kundennummer</div><div class="kv-val"><code>${escapeHtml(loan.customer_number || "–")}</code></div>
            <div class="kv-key">Darlehensnehmer</div><div class="kv-val">${escapeHtml(borrowers || "–")}</div>
            <div class="kv-key">Ursprungsbetrag</div><div class="kv-val">${escapeHtml(formatMoney(orig, "EUR", false))}</div>
            <div class="kv-key">Sollzins / Effektiv</div><div class="kv-val">${escapeHtml(formatPct(loan.nominal_interest_pct))} p.a. / ${escapeHtml(formatPct(loan.effective_interest_pct))}</div>
            <div class="kv-key">Zinsfestschreibung</div><div class="kv-val">bis <strong>${escapeHtml(formatDate(loan.fixed_rate_until))}</strong> (${escapeHtml(String(loan.remaining_rates_until_fixed_end ?? "–"))} Raten offen)</div>
            <div class="kv-key">Aktuelle Rate</div><div class="kv-val"><strong>${escapeHtml(formatMoney(loan.current_monthly_rate_eur, "EUR", false))}</strong> zum ${escapeHtml(String(loan.payment_day || 30))}. / Monat (${escapeHtml(formatPct(loan.current_repayment_pct))} Tilgung)</div>
            <div class="kv-key">Letzte Aufteilung</div><div class="kv-val">Tilgung ${escapeHtml(formatMoney(loan.latest_repayment_eur, "EUR", false))} · Zinsen ${escapeHtml(formatMoney(loan.latest_interest_eur, "EUR", false))}</div>
            <div class="kv-key">Sondertilgung</div><div class="kv-val">bis <strong>${escapeHtml(formatMoney(loan.special_repayment_max_eur, "EUR", false))}/Jahr</strong> (${escapeHtml(formatPct(loan.special_repayment_pct))}, mind. ${escapeHtml(formatMoney(loan.special_repayment_min_eur, "EUR", false))})</div>
            <div class="kv-key">Tilgungssatzänderung</div><div class="kv-val">${escapeHtml(loan.repayment_rate_change || "–")}</div>
            <div class="kv-key">Prolongation</div><div class="kv-val">${escapeHtml(loan.follow_up_offer_notice || "–")}</div>
          </div>
        </div>

        <div class="detail-section">
          <h3>Beleihungsobjekt &amp; Grundschuld</h3>
          <div class="kv-grid">
            <div class="kv-key">Objekt</div><div class="kv-val"><strong>${escapeHtml(prop.address || "–")}</strong></div>
            <div class="kv-key">Objektart</div><div class="kv-val">${escapeHtml(prop.type || "–")} (${escapeHtml(String(prop.living_area_sqm || "–"))} m²)</div>
            <div class="kv-key">Schätzwert (ESIS)</div><div class="kv-val">${escapeHtml(formatMoney(prop.estimated_value_eur, "EUR", false))}</div>
            <div class="kv-key">Grundschuld</div><div class="kv-val">${escapeHtml(formatMoney(prop.land_charge_eur, "EUR", false))} · ${escapeHtml(prop.land_charge_rank || "–")}</div>
            <div class="kv-key">Notar / Urkunde</div><div class="kv-val">${escapeHtml(prop.notary || "–")} (${escapeHtml(prop.notary_deed || "–")})</div>
            <div class="kv-key">Grundbuch</div><div class="kv-val">${escapeHtml(prop.land_register || "–")}</div>
          </div>
        </div>

        <div class="detail-section">
          <h3>Kontakt &amp; Dokumentenordner</h3>
          <div class="kv-grid">
            <div class="kv-key">Bank</div><div class="kv-val">${escapeHtml(contact.institution || "ING-DiBa AG")}</div>
            <div class="kv-key">Telefon / E-Mail</div><div class="kv-val">${escapeHtml(contact.phone || "–")} · ${escapeHtml(contact.email || "–")}</div>
            <div class="kv-key">Onlinebanking</div><div class="kv-val"><a href="${escapeHtml(contact.portal_url || "https://www.ing.de")}" target="_blank" rel="noopener">${escapeHtml(contact.portal_url || "https://www.ing.de")}</a><div class="acc-name-sub">${escapeHtml(contact.login_hint || "")}</div></div>
            <div class="kv-key">Dokumente (read-only)</div><div class="kv-val"><code>${escapeHtml(d.source_root || "–")}</code></div>
          </div>
          <div class="btn-row" style="margin-top:12px;">
            <button type="button" class="btn btn-primary btn-sm" id="btn-ing-det-docs">Wichtige Dokumente öffnen →</button>
            <button type="button" class="btn btn-secondary btn-sm" id="btn-ing-det-update">Update-Bereich</button>
          </div>
        </div>
      `;
      const btnD = document.getElementById("btn-ing-det-docs");
      const btnU = document.getElementById("btn-ing-det-update");
      if (btnD) btnD.addEventListener("click", () => shell().switchView("ing-dokumente"));
      if (btnU) btnU.addEventListener("click", () => shell().switchView("ing-update"));
    }
  }

  // ---------- Render: ING Documents ----------

  function renderDocumentsList() {
    const resp = ingState.docsResp;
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

    if (!docs.some((d) => d.doc_id === ingState.selectedDocId)) {
      ingState.selectedDocId = docs[0].doc_id;
    }

    const rows = docs
      .map((doc) => {
        const selected = doc.doc_id === ingState.selectedDocId ? "selected" : "";
        const catLabel = CATEGORY_LABELS[doc.category] || doc.category || "Sonstiges";
        const typeLabel = DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type || "Dokument";
        const impPill = doc.important
          ? `<span class="pill pill-ok">★ Wichtig</span>`
          : `<span class="pill pill-muted">Archiv</span>`;
        const encBadge = doc.encrypted ? ` <span class="pill pill-warn" title="Passwortgeschütztes PDF">🔒</span>` : "";
        const metaLine = [
          doc.doc_date ? formatDate(doc.doc_date) : "ohne Datum",
          catLabel,
          typeLabel,
          doc.pages ? `${doc.pages} S.` : doc.encrypted ? "geschützt" : null,
          formatSize(doc.file_size),
        ]
          .filter(Boolean)
          .join(" · ");

        return `
          <tr class="${selected}" data-ing-doc="${escapeHtml(doc.doc_id)}">
            <td>
              <div class="acc-name-main">${escapeHtml(doc.title || doc.filename)}${encBadge}</div>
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

    els.docsList.querySelectorAll("tr[data-ing-doc]").forEach((row) => {
      row.addEventListener("click", () => {
        ingState.selectedDocId = row.getAttribute("data-ing-doc");
        els.docsList.querySelectorAll("tr[data-ing-doc]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-ing-doc") === ingState.selectedDocId);
        });
        const found = docs.find((d) => d.doc_id === ingState.selectedDocId);
        if (found) renderDocumentDetails(found);
      });
    });

    const active = docs.find((d) => d.doc_id === ingState.selectedDocId) || docs[0];
    if (active) renderDocumentDetails(active);
  }

  function renderDocumentDetails(doc) {
    if (!els.docDetails) return;
    const { escapeHtml, formatDate } = shell();
    if (els.docDetailTitle) els.docDetailTitle.textContent = doc.title || doc.filename;

    const catLabel = CATEGORY_LABELS[doc.category] || doc.category || "Sonstiges";
    const typeLabel = DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type || "Dokument";
    const isPdf = String(doc.filename || "").toLowerCase().endsWith(".pdf");

    let previewHtml = "";
    if (!doc.exists || !doc.api_url) {
      previewHtml = `<div class="placeholder-card"><p>Originaldatei wurde unter dem hinterlegten Pfad nicht gefunden.</p></div>`;
    } else if (doc.encrypted) {
      previewHtml = `
        <div class="placeholder-card">
          <h3>🔒 Passwortgeschütztes / nicht lesbares PDF</h3>
          <p>Diese Datei aus dem ING-Portal ist passwortgeschützt oder beschädigt. Du kannst sie über „Original öffnen“ direkt herunterladen/öffnen.</p>
        </div>
      `;
    } else if (isPdf) {
      previewHtml = `
        <div class="detail-section">
          <h3>PDF-Vorschau (read-only)</h3>
          <iframe src="${escapeHtml(doc.api_url)}" title="${escapeHtml(doc.filename)}" style="width:100%;height:520px;border:1px solid var(--border);border-radius:8px;background:#fff;"></iframe>
        </div>
      `;
    } else {
      previewHtml = `
        <div class="placeholder-card">
          <h3>Word-/Textdokument</h3>
          <p>Für <code>${escapeHtml(doc.filename)}</code> ist keine Browser-Vorschau verfügbar. Nutze „Original öffnen / herunterladen“.</p>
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
          <button type="button" class="btn ${doc.important ? "btn-primary" : "btn-secondary"} btn-sm" id="btn-ing-toggle-important">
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
          <div class="kv-key">Konto / Vorgang</div><div class="kv-val"><code>${escapeHtml(doc.account_number || "2010885408")}</code> · <code>${escapeHtml(doc.reference || "0311154981 (1)")}</code></div>
          <div class="kv-key">Größe / Seiten</div><div class="kv-val">${escapeHtml(formatSize(doc.file_size))}${doc.pages ? ` · ${doc.pages} Seiten` : doc.encrypted ? " · 🔒 geschützt" : ""}</div>
          <div class="kv-key">SHA-256</div><div class="kv-val"><code style="font-size:11px;">${escapeHtml((doc.sha256 || "").slice(0, 16))}…</code></div>
        </div>
        <div class="btn-row" style="margin-top:10px;">
          ${doc.exists && doc.api_url ? `<a class="btn btn-primary btn-sm" href="${escapeHtml(doc.api_url)}" target="_blank" rel="noopener">Original öffnen ↗</a>` : ""}
        </div>
      </div>

      <div class="detail-section">
        <h3>Eigene Notiz (nur lokal in Home-Office gespeichert)</h3>
        <textarea id="ing-doc-notes-input" rows="2" style="width:100%;margin-bottom:8px;" placeholder="Notiz zu diesem Dokument …">${escapeHtml(doc.notes || "")}</textarea>
        <div class="btn-row">
          <button type="button" class="btn btn-secondary btn-sm" id="btn-ing-save-notes">Notiz speichern</button>
        </div>
      </div>

      ${previewHtml}
    `;

    const btnImp = document.getElementById("btn-ing-toggle-important");
    if (btnImp) {
      btnImp.addEventListener("click", () => {
        patchDocument(doc.doc_id, { important: !doc.important });
      });
    }
    const btnNotes = document.getElementById("btn-ing-save-notes");
    if (btnNotes) {
      btnNotes.addEventListener("click", () => {
        const input = document.getElementById("ing-doc-notes-input");
        patchDocument(doc.doc_id, { notes: input ? input.value : "" });
      });
    }
  }

  // ---------- Render: ING Update ----------

  function renderUpdateView() {
    const d = ingState.overview;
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
          <h3>Update-Funktionen für ING Baufinanzierung</h3>
          <span class="subtitle">Weitere Automatisierungen folgen später</span>
        </div>
        ${cards || `<div class="placeholder-card"><h3>Update folgt später</h3><p>Hier werden künftig Funktionen zum Aktualisieren von Restschuld, Umsatzanzeigen und Sondertilgungen ergänzt.</p></div>`}
      </div>
    `;

    if (els.updateDetails) {
      const scan = ingState.lastRescan;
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
        : `<p class="subtitle">Noch kein manueller Ordner-Scan in dieser Sitzung gestartet. Nutze „↻ Ordner scannen“, um neue Dateien aus <code>${escapeHtml(d?.source_root || "D:\\Users\\Sachindra\\Documents\\Banken\\ING")}</code> read-only aufzunehmen.</p>`;

      els.updateDetails.innerHTML = `
        <div class="detail-section">
          <h3>Dokumentenordner-Sync (Read-Only)</h3>
          ${scanHtml}
          <div class="btn-row" style="margin-top:12px;">
            <button type="button" class="btn btn-primary btn-sm" id="btn-ing-upd-det-rescan">↻ Ordner jetzt scannen</button>
            <button type="button" class="btn btn-secondary btn-sm" id="btn-ing-upd-det-docs">Zu den Dokumenten →</button>
          </div>
        </div>
        <div class="detail-section">
          <h3>Hinweis zum Datenschutz &amp; Schreibschutz</h3>
          <p class="subtitle">Originaldateien unter <code>${escapeHtml(d?.source_root || "D:\\Users\\Sachindra\\Documents\\Banken\\ING")}</code> werden niemals verändert, umbenannt oder gelöscht. Alle Metadaten und Kreditstände liegen ausschließlich unter <code>data/banken/</code>.</p>
        </div>
      `;
      const btnR = document.getElementById("btn-ing-upd-det-rescan");
      const btnD = document.getElementById("btn-ing-upd-det-docs");
      if (btnR) btnR.addEventListener("click", rescanDocuments);
      if (btnD) btnD.addEventListener("click", () => shell().switchView("ing-dokumente"));
    }
  }

  // ---------- Event Wiring ----------

  function init() {
    if (els.btnGoDocs) els.btnGoDocs.addEventListener("click", () => shell().switchView("ing-dokumente"));
    if (els.btnGoUpdate) els.btnGoUpdate.addEventListener("click", () => shell().switchView("ing-update"));
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", loadOverview);

    if (els.btnDocsBack) els.btnDocsBack.addEventListener("click", () => shell().switchView("bank-ing"));
    if (els.btnDocsRescan) els.btnDocsRescan.addEventListener("click", rescanDocuments);
    if (els.btnUpdateBack) els.btnUpdateBack.addEventListener("click", () => shell().switchView("bank-ing"));
    if (els.btnUpdateRescan) els.btnUpdateRescan.addEventListener("click", rescanDocuments);

    if (els.filterImportant) els.filterImportant.addEventListener("change", loadDocuments);
    if (els.filterCategory) els.filterCategory.addEventListener("change", loadDocuments);
    if (els.filterQuery) {
      els.filterQuery.addEventListener("input", () => {
        clearTimeout(ingState.filterTimer);
        ingState.filterTimer = setTimeout(loadDocuments, 180);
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

    // Initial badge load
    loadOverview();
  }

  window.HomeOfficeIng = {
    onActivateOverview() {
      loadOverview();
    },
    onActivateDocs() {
      loadDocuments();
    },
    onActivateUpdate() {
      if (!ingState.overview) {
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

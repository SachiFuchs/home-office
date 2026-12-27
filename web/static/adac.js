/* Home-Office Banken · ADAC Kreditkarte (Solaris SE · Goldkartendoppel, Umsätze, Dokumente & Update) */

(() => {
  "use strict";

  const CATEGORY_LABELS = {
    karten: "Karten (aktuell)",
    vertrag: "Vertrag / Grundlagen",
    bedingungen: "Bedingungen / 3-D Secure",
    abrechnung: "Abrechnungen / CSV",
    sicherheit: "Sicherheit / Sperren",
    karten_archiv: "Karten (Archiv)",
    sonstiges: "Sonstiges",
  };

  const DOC_TYPE_LABELS = {
    kartenscan: "Kartenscan",
    anschreiben: "Anschreiben",
    vertragsunterlage: "Vertragsunterlage",
    bedingungen: "Bedingungen",
    abrechnung_pdf: "Kartenabrechnung (PDF)",
    umsatz_csv: "Umsatzexport (CSV)",
    sicherheitshinweis: "Sicherheit / Sperre",
    kartenscan_alt: "Kartenscan (Archiv)",
    sonstiges: "Sonstiges",
  };

  const TXN_KIND_LABELS = {
    expense: "Ausgabe",
    fee: "Gebühr",
    credit: "Gutschrift",
    settlement: "Ausgleich",
  };

  const adacState = {
    overview: null,
    docsResp: null,
    selectedCardId: null,
    selectedDocId: null,
    lastRescan: null,
    filterTimer: null,
  };

  const els = {
    // Nav badges
    navBadge: document.getElementById("nav-adac-badge"),
    navDocsCount: document.getElementById("nav-adac-docs-count"),

    // Overview
    title: document.getElementById("adac-overview-title"),
    subtitle: document.getElementById("adac-overview-subtitle"),
    kpis: document.getElementById("adac-overview-kpis"),
    cardsSubtitle: document.getElementById("adac-cards-subtitle"),
    cardsWrap: document.getElementById("adac-cards-wrap"),
    txnsSubtitle: document.getElementById("adac-txns-subtitle"),
    txnsWrap: document.getElementById("adac-txns-wrap"),
    txnsFilterQuery: document.getElementById("adac-txns-filter-query"),
    txnsFilterKind: document.getElementById("adac-txns-filter-kind"),
    detailsTitle: document.getElementById("adac-detail-title"),
    details: document.getElementById("adac-details-body"),
    btnGoDocs: document.getElementById("btn-adac-go-docs"),
    btnGoUpdate: document.getElementById("btn-adac-go-update"),
    btnRefresh: document.getElementById("btn-adac-refresh"),

    // Documents
    docsSubtitle: document.getElementById("adac-docs-subtitle"),
    docsList: document.getElementById("adac-docs-list"),
    docDetailTitle: document.getElementById("adac-doc-detail-title"),
    docDetails: document.getElementById("adac-doc-details-body"),
    docsSumShown: document.getElementById("adac-docs-sum-shown"),
    docsSumImportant: document.getElementById("adac-docs-sum-important"),
    docsSumTotal: document.getElementById("adac-docs-sum-total"),
    filterQuery: document.getElementById("adac-docs-filter-query"),
    filterCategory: document.getElementById("adac-docs-filter-category"),
    filterImportant: document.getElementById("adac-docs-filter-important"),
    btnFilterReset: document.getElementById("btn-adac-docs-filter-reset"),
    btnDocsBack: document.getElementById("btn-adac-docs-back"),
    btnDocsRescan: document.getElementById("btn-adac-docs-rescan"),

    // Update
    updateBody: document.getElementById("adac-update-body"),
    updateDetails: document.getElementById("adac-update-details-body"),
    btnUpdateBack: document.getElementById("btn-adac-update-back"),
    btnUpdateRescan: document.getElementById("btn-adac-update-rescan"),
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

  function formatInt(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return new Intl.NumberFormat("de-DE").format(Number(val));
  }

  function updateNavBadges(data) {
    if (!data) return;
    if (els.navBadge) {
      const cardCount = (data.cards || []).length || 2;
      els.navBadge.textContent = String(cardCount);
    }
    if (els.navDocsCount) {
      const imp = data.important_documents ?? data.important_count ?? 0;
      const tot = data.total_documents ?? data.total_count ?? 0;
      els.navDocsCount.textContent = `${imp}/${tot}`;
    }
  }

  // ---------- API Loaders ----------

  async function loadOverview() {
    try {
      const data = await shell().apiJson("/api/banks/adac");
      adacState.overview = data;
      updateNavBadges(data);
      renderOverview();
      renderUpdateView();
    } catch (err) {
      shell().setStatus("error", `ADAC-Übersicht Fehler: ${err.message}`);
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
      const data = await shell().apiJson(`/api/banks/adac/documents${qs ? `?${qs}` : ""}`);
      adacState.docsResp = data;
      updateNavBadges({
        cards: adacState.overview?.cards || [],
        important_count: data.important_count,
        total_count: data.total_count,
      });
      renderDocumentsList();
    } catch (err) {
      shell().setStatus("error", `ADAC-Dokumente Fehler: ${err.message}`);
    }
  }

  async function rescanDocuments() {
    try {
      shell().setStatus("working", "Scanne ADAC-Dokumentenordner (read-only) …");
      const res = await shell().apiJson("/api/banks/adac/documents/rescan", { method: "POST" });
      adacState.lastRescan = res;
      shell().setStatus(
        "ready",
        `ADAC-Scan abgeschlossen: ${res.added} neu, ${res.updated} aktualisiert, ${res.total_count} gesamt`
      );
      await loadOverview();
      await loadDocuments();
    } catch (err) {
      shell().setStatus("error", `ADAC-Scan fehlgeschlagen: ${err.message}`);
    }
  }

  async function patchDocument(docId, patch) {
    try {
      const res = await shell().apiJson(
        `/api/banks/adac/documents/${encodeURIComponent(docId)}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(patch),
        }
      );
      shell().setStatus("ready", "ADAC-Dokument-Metadaten gespeichert");
      await loadDocuments();
      if (adacState.overview) {
        adacState.overview.important_documents = res.important_count;
        adacState.overview.total_documents = res.total_count;
        updateNavBadges(adacState.overview);
      }
      return res;
    } catch (err) {
      shell().setStatus("error", `Speichern fehlgeschlagen: ${err.message}`);
      return null;
    }
  }

  // ---------- Render: ADAC Overview ----------

  function renderOverview() {
    const d = adacState.overview;
    if (!d || !els.kpis) return;
    const { escapeHtml, formatMoney, formatDate } = shell();
    const acc = d.account || {};
    const bonus = d.bonus || {};
    const cards = d.cards || [];
    const sum26 = d.summary_2026 || {};

    const bal = Number(acc.balance_eur ?? 0);
    const limit = Number(acc.credit_limit_eur ?? 3000);
    const exp26 = Number(sum26.expenses_total_eur ?? 0);

    if (els.title) els.title.textContent = `${d.name || "ADAC Kreditkarte"} · Solaris SE`;
    if (els.subtitle) {
      els.subtitle.textContent = `${d.product_name || "ADAC Goldkartendoppel"} · Abrechnung ${formatDate(acc.statement_date || d.as_of_date)} · Kundennummer ${d.holder?.customer_number || "–"}`;
    }

    els.kpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Kontostand (Guthaben)</span>
        <strong class="kpi-value ${bal >= 0 ? "amount-pos" : "amount-neg"}">${escapeHtml(formatMoney(bal, "EUR", false))}</strong>
        <span class="kpi-sub">Abrechnung ${escapeHtml(formatDate(acc.statement_date || d.as_of_date))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Verfügungsrahmen</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(limit, "EUR", false))}</strong>
        <span class="kpi-sub">Verfügbar: ${escapeHtml(formatMoney(acc.available_eur ?? limit + bal, "EUR", false))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">ADAC Boni</span>
        <strong class="kpi-value">+${escapeHtml(formatInt(bonus.current_points))}</strong>
        <span class="kpi-sub">Ziel ${escapeHtml(formatInt(bonus.target_points))} · noch ${escapeHtml(formatInt(bonus.remaining_points))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Ausgaben 2026</span>
        <strong class="kpi-value amount-neg">${escapeHtml(formatMoney(exp26, "EUR", false))}</strong>
        <span class="kpi-sub">${escapeHtml(String(sum26.transaction_count ?? (d.recent_transactions || []).length))} Buchungen (inkl. 99,90 € Jahrespreis)</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Wichtige Dokumente</span>
        <strong class="kpi-value">${escapeHtml(String(d.important_documents ?? 0))} / ${escapeHtml(String(d.total_documents ?? 0))}</strong>
        <span class="kpi-sub">${d.source_exists ? "Ordner verbunden (read-only)" : "Ordner nicht gefunden"}</span>
      </div>
    `;

    if (!cards.some((c) => c.id === adacState.selectedCardId)) {
      adacState.selectedCardId = cards[0]?.id || null;
    }

    if (els.cardsWrap) {
      if (!cards.length) {
        els.cardsWrap.innerHTML = `<div class="empty-state">Keine Karten hinterlegt.</div>`;
      } else {
        const rows = cards
          .map((c) => {
            const selected = c.id === adacState.selectedCardId ? "selected" : "";
            const lim = c.security_limits;
            let limitPill = `<span class="pill pill-muted">Standard</span>`;
            if (lim) {
              limitPill = lim.in_store_payment
                ? `<span class="pill pill-ok">Online &amp; Vor Ort aktiv</span>`
                : `<span class="pill pill-warn">Nur Internet · Vor Ort geblockt</span>`;
            }
            return `
              <tr class="${selected}" data-adac-card="${escapeHtml(c.id)}">
                <td>
                  <div class="acc-name-main">ADAC ${escapeHtml(c.brand)} (${escapeHtml(c.tier || "Gold")})</div>
                  <div class="acc-name-sub">${escapeHtml(c.holder || "–")} · ${escapeHtml(c.issuer || "Solaris SE")}</div>
                </td>
                <td><code>${escapeHtml(c.card_number_masked || "–")}</code></td>
                <td><strong>${escapeHtml(c.valid_until || "–")}</strong></td>
                <td>${limitPill}</td>
                <td class="col-right"><span class="pill pill-ok">${escapeHtml(c.status || "Aktiv")}</span></td>
              </tr>
            `;
          })
          .join("");
        els.cardsWrap.innerHTML = `
          <table class="accounts-table">
            <thead>
              <tr>
                <th>Karte</th>
                <th>Kartennummer</th>
                <th>Gültig bis</th>
                <th>Sicherheitslimits</th>
                <th class="col-right">Status</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        `;
        els.cardsWrap.querySelectorAll("tr[data-adac-card]").forEach((row) => {
          row.addEventListener("click", () => {
            adacState.selectedCardId = row.getAttribute("data-adac-card");
            els.cardsWrap.querySelectorAll("tr[data-adac-card]").forEach((r) => {
              r.classList.toggle("selected", r.getAttribute("data-adac-card") === adacState.selectedCardId);
            });
            renderDetails();
          });
        });
      }
    }

    renderTransactionsTable();
    renderDetails();
  }

  function renderTransactionsTable() {
    const d = adacState.overview;
    if (!d || !els.txnsWrap) return;
    const { escapeHtml, formatMoney, formatDate } = shell();
    const allTxns = d.recent_transactions || [];
    const q = (els.txnsFilterQuery?.value || "").trim().toLowerCase();
    const kind = els.txnsFilterKind?.value || "all";

    const filtered = allTxns.filter((t) => {
      if (kind !== "all" && t.kind !== kind) return false;
      if (q) {
        const hay = `${t.merchant || ""} ${t.category || ""} ${t.note || ""} ${t.amount_eur ?? ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (els.txnsSubtitle) {
      els.txnsSubtitle.textContent = `${filtered.length} von ${allTxns.length} Buchungen (2026)`;
    }

    if (!filtered.length) {
      els.txnsWrap.innerHTML = `<div class="empty-state">Keine Umsätze für den aktuellen Filter.</div>`;
      return;
    }

    const rows = filtered
      .map((t) => {
        const amt = Number(t.amount_eur ?? 0);
        const cls = amt >= 0 ? "amount-pos" : "amount-neg";
        const kindLabel = TXN_KIND_LABELS[t.kind] || t.kind || "";
        return `
          <tr>
            <td>${escapeHtml(formatDate(t.booking_date))}</td>
            <td>
              <div class="acc-name-main">${escapeHtml(t.merchant || "–")}</div>
              <div class="acc-name-sub">${escapeHtml(t.category || "Sonstiges")}${t.note ? ` · ${escapeHtml(t.note)}` : ""}</div>
            </td>
            <td><span class="pill pill-muted">${escapeHtml(kindLabel)}</span></td>
            <td class="col-right"><strong class="${cls}">${escapeHtml(formatMoney(amt, "EUR", false))}</strong></td>
          </tr>
        `;
      })
      .join("");

    els.txnsWrap.innerHTML = `
      <table class="accounts-table">
        <thead>
          <tr>
            <th>Datum</th>
            <th>Händler / Kategorie</th>
            <th>Art</th>
            <th class="col-right">Betrag</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    `;
  }

  function renderDetails() {
    const d = adacState.overview;
    if (!d || !els.details) return;
    const { escapeHtml, formatMoney, formatDate } = shell();
    const acc = d.account || {};
    const holder = d.holder || {};
    const bonus = d.bonus || {};
    const contact = d.contact || {};
    const cards = d.cards || [];
    const activeCard = cards.find((c) => c.id === adacState.selectedCardId) || cards[0];
    const bal = Number(acc.balance_eur ?? 0);
    const balCls = bal >= 0 ? "amount-pos" : "amount-neg";

    if (els.detailsTitle) {
      els.detailsTitle.textContent = activeCard
        ? `ADAC · ${activeCard.brand} (${activeCard.card_number_masked})`
        : "ADAC Kreditkarte · Details";
    }

    let limitsHtml = "";
    if (activeCard && activeCard.security_limits) {
      const sl = activeCard.security_limits;
      const badge = (on) =>
        on ? `<span class="pill pill-ok">Einsetzbar</span>` : `<span class="pill pill-warn">Geblockt</span>`;
      limitsHtml = `
        <div class="detail-section">
          <h3>Sicherheitslimits (${escapeHtml(activeCard.brand)})</h3>
          <div class="kv-grid">
            <div class="kv-key">Einsatz im Internet</div><div class="kv-val">${badge(sl.online_payment)}</div>
            <div class="kv-key">Einsatz vor Ort / Automat</div><div class="kv-val">${badge(sl.in_store_payment)}</div>
            <div class="kv-key">Weltweit</div><div class="kv-val">${badge(sl.worldwide)}</div>
            <div class="kv-key">Europa</div><div class="kv-val">${badge(sl.europe)}</div>
            <div class="kv-key">Deutschland</div><div class="kv-val">${badge(sl.germany)}</div>
          </div>
          ${sl.note ? `<p class="subtitle" style="margin-top:8px;">ℹ ${escapeHtml(sl.note)}</p>` : ""}
        </div>
      `;
    } else if (activeCard) {
      limitsHtml = `
        <div class="detail-section">
          <h3>Karten-Hinweis (${escapeHtml(activeCard.brand)})</h3>
          <p class="subtitle">${escapeHtml(activeCard.notes || "Keine gesonderten Sicherheitslimits hinterlegt.")}</p>
        </div>
      `;
    }

    els.details.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount ${balCls}">${escapeHtml(formatMoney(bal, "EUR", false))}</div>
          <div class="detail-counterparty-title">${escapeHtml(acc.name || "ADAC Kartenkonto")}</div>
          <div class="subtitle">Verfügungsrahmen ${escapeHtml(formatMoney(acc.credit_limit_eur ?? 3000, "EUR", false))} · Abrechnung ${escapeHtml(formatDate(acc.statement_date))}</div>
        </div>
        <div><span class="pill pill-ok">${escapeHtml(d.status || "Aktiv")}</span></div>
      </div>

      ${limitsHtml}

      <div class="detail-section">
        <h3>Kartenkonto &amp; Abrechnung</h3>
        <div class="kv-grid">
          <div class="kv-key">Karteninhaber</div><div class="kv-val">${escapeHtml(holder.name || "–")}</div>
          <div class="kv-key">Kundennummer</div><div class="kv-val"><code>${escapeHtml(holder.customer_number || "–")}</code></div>
          <div class="kv-key">ADAC Mitgliedsnr.</div><div class="kv-val"><code>${escapeHtml(holder.adac_member_number || "–")}</code></div>
          <div class="kv-key">IBAN Kartenkonto</div><div class="kv-val"><code>${escapeHtml(acc.iban_masked || "–")}</code></div>
          <div class="kv-key">Gläubiger-ID</div><div class="kv-val"><code>${escapeHtml(acc.creditor_id || "–")}</code></div>
          <div class="kv-key">Abrechnungszeitraum</div><div class="kv-val">${escapeHtml(acc.statement_period || "–")}</div>
          <div class="kv-key">Jahreskartenpreis</div><div class="kv-val">${escapeHtml(formatMoney(acc.annual_fee_eur ?? 99.9, "EUR", false))} (zuletzt ${escapeHtml(formatDate(acc.last_annual_fee_date))})</div>
          <div class="kv-key">Dokumentenordner</div><div class="kv-val"><code>${escapeHtml(d.source_root || "–")}</code></div>
        </div>
        ${acc.notes ? `<p class="subtitle" style="margin-top:8px;">${escapeHtml(acc.notes)}</p>` : ""}
        <div class="btn-row" style="margin-top:12px;">
          <button type="button" class="btn btn-primary btn-sm" id="btn-adac-det-docs">Wichtige Dokumente (${escapeHtml(String(d.important_documents ?? 0))}) →</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-adac-det-update">Update-Bereich</button>
        </div>
      </div>

      <div class="detail-section">
        <h3>Bonusprogramm (${escapeHtml(bonus.program || "ADAC Boni")})</h3>
        <div class="kv-grid">
          <div class="kv-key">Aktueller Stand</div><div class="kv-val"><strong>+${escapeHtml(formatInt(bonus.current_points))}</strong></div>
          <div class="kv-key">Bis zum Ziel (${escapeHtml(formatInt(bonus.target_points))})</div><div class="kv-val">+${escapeHtml(formatInt(bonus.remaining_points))}</div>
          <div class="kv-key">Prämie</div><div class="kv-val">${escapeHtml(bonus.reward || "–")}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Kontakt &amp; Notruf (24h)</h3>
        <div class="kv-grid">
          <div class="kv-key">Karten-Service (24h)</div><div class="kv-val"><code>${escapeHtml(contact.phone_24h || "089 76 76 17 50")}</code></div>
          <div class="kv-key">ADAC Info-Service</div><div class="kv-val"><code>${escapeHtml(contact.info_service || "–")}</code></div>
          <div class="kv-key">Pannenhilfe DE / Ausland</div><div class="kv-val"><code>${escapeHtml(contact.roadside_de || "–")}</code> · <code>${escapeHtml(contact.roadside_abroad || "–")}</code></div>
          <div class="kv-key">Portal</div><div class="kv-val"><a href="${escapeHtml(contact.portal_url || "https://banking.adac-kreditkarte.de")}" target="_blank" rel="noopener">${escapeHtml(contact.portal_url || "banking.adac-kreditkarte.de")}</a></div>
          <div class="kv-key">Anschrift</div><div class="kv-val">${escapeHtml(contact.institution || "Solaris SE")} · ${escapeHtml(contact.postal_address || "")}</div>
        </div>
      </div>
    `;

    const btnD = document.getElementById("btn-adac-det-docs");
    const btnU = document.getElementById("btn-adac-det-update");
    if (btnD) btnD.addEventListener("click", () => shell().switchView("adac-dokumente"));
    if (btnU) btnU.addEventListener("click", () => shell().switchView("adac-update"));
  }

  // ---------- Render: ADAC Documents ----------

  function renderDocumentsList() {
    const resp = adacState.docsResp;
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
        els.docDetails.innerHTML = `<div class="empty-state">Wähle links ein Dokument aus oder passe die Filter an.</div>`;
      }
      return;
    }

    if (!docs.some((d) => d.doc_id === adacState.selectedDocId)) {
      adacState.selectedDocId = docs[0].doc_id;
    }

    const rows = docs
      .map((doc) => {
        const selected = doc.doc_id === adacState.selectedDocId ? "selected" : "";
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
          <tr class="${selected}" data-adac-doc="${escapeHtml(doc.doc_id)}">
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

    els.docsList.querySelectorAll("tr[data-adac-doc]").forEach((row) => {
      row.addEventListener("click", () => {
        adacState.selectedDocId = row.getAttribute("data-adac-doc");
        els.docsList.querySelectorAll("tr[data-adac-doc]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-adac-doc") === adacState.selectedDocId);
        });
        const found = docs.find((d) => d.doc_id === adacState.selectedDocId);
        if (found) renderDocumentDetails(found);
      });
    });

    const active = docs.find((d) => d.doc_id === adacState.selectedDocId) || docs[0];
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
          <h3>🔒 Passwortgeschütztes PDF</h3>
          <p>Diese Datei ist passwortgeschützt. Nutze „Original öffnen“ zum Herunterladen.</p>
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
          <h3>Bild-Vorschau (read-only)</h3>
          <img src="${escapeHtml(doc.api_url)}" alt="${escapeHtml(doc.filename)}" style="max-width:100%;border:1px solid var(--border);border-radius:8px;" />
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
          <button type="button" class="btn ${doc.important ? "btn-primary" : "btn-secondary"} btn-sm" id="btn-adac-toggle-important">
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
          <div class="kv-key">Größe / Seiten</div><div class="kv-val">${escapeHtml(formatSize(doc.file_size))}${doc.pages ? ` · ${doc.pages} Seiten` : ""}</div>
          <div class="kv-key">SHA-256</div><div class="kv-val"><code style="font-size:11px;">${escapeHtml((doc.sha256 || "").slice(0, 16))}…</code></div>
        </div>
        <div class="btn-row" style="margin-top:10px;">
          ${doc.exists && doc.api_url ? `<a class="btn btn-primary btn-sm" href="${escapeHtml(doc.api_url)}" target="_blank" rel="noopener">Original öffnen ↗</a>` : ""}
        </div>
      </div>

      <div class="detail-section">
        <h3>Eigene Notiz (nur lokal in Home-Office gespeichert)</h3>
        <textarea id="adac-doc-notes-input" rows="2" style="width:100%;margin-bottom:8px;" placeholder="Notiz zu diesem Dokument …">${escapeHtml(doc.notes || "")}</textarea>
        <div class="btn-row">
          <button type="button" class="btn btn-secondary btn-sm" id="btn-adac-save-notes">Notiz speichern</button>
        </div>
      </div>

      ${previewHtml}
    `;

    const btnImp = document.getElementById("btn-adac-toggle-important");
    if (btnImp) {
      btnImp.addEventListener("click", () => {
        patchDocument(doc.doc_id, { important: !doc.important });
      });
    }
    const btnNotes = document.getElementById("btn-adac-save-notes");
    if (btnNotes) {
      btnNotes.addEventListener("click", () => {
        const input = document.getElementById("adac-doc-notes-input");
        patchDocument(doc.doc_id, { notes: input ? input.value : "" });
      });
    }
  }

  // ---------- Render: ADAC Update ----------

  function renderUpdateView() {
    const d = adacState.overview;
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
          <h3>Update-Funktionen für ADAC Kreditkarte</h3>
          <span class="subtitle">Weitere Automatisierungen folgen später</span>
        </div>
        ${cards || `<div class="placeholder-card"><h3>Update folgt später</h3><p>Hier werden künftig Funktionen zum Importieren neuer Abrechnungen und Umsätze ergänzt.</p></div>`}
      </div>
    `;

    if (els.updateDetails) {
      const scan = adacState.lastRescan;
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
        : `<p class="subtitle">Noch kein manueller Ordner-Scan in dieser Sitzung gestartet. Nutze „↻ Ordner scannen“, um neue Dateien aus <code>${escapeHtml(d?.source_root || "D:\\Users\\Sachindra\\Documents\\Banken\\ADAC Kreditkarte")}</code> read-only aufzunehmen.</p>`;

      els.updateDetails.innerHTML = `
        <div class="detail-section">
          <h3>Dokumentenordner-Sync (Read-Only)</h3>
          ${scanHtml}
          <div class="btn-row" style="margin-top:12px;">
            <button type="button" class="btn btn-primary btn-sm" id="btn-adac-upd-det-rescan">↻ Ordner jetzt scannen</button>
            <button type="button" class="btn btn-secondary btn-sm" id="btn-adac-upd-det-docs">Zu den Dokumenten →</button>
          </div>
        </div>
        <div class="detail-section">
          <h3>Hinweis zum Datenschutz &amp; Schreibschutz</h3>
          <p class="subtitle">Originaldateien unter <code>${escapeHtml(d?.source_root || "D:\\Users\\Sachindra\\Documents\\Banken\\ADAC Kreditkarte")}</code> werden niemals verändert, umbenannt oder gelöscht. Vollständige Kartennummern und CVV/CVC werden nicht gespeichert.</p>
        </div>
      `;
      const btnR = document.getElementById("btn-adac-upd-det-rescan");
      const btnD = document.getElementById("btn-adac-upd-det-docs");
      if (btnR) btnR.addEventListener("click", rescanDocuments);
      if (btnD) btnD.addEventListener("click", () => shell().switchView("adac-dokumente"));
    }
  }

  // ---------- Event Wiring ----------

  function init() {
    if (els.btnGoDocs) els.btnGoDocs.addEventListener("click", () => shell().switchView("adac-dokumente"));
    if (els.btnGoUpdate) els.btnGoUpdate.addEventListener("click", () => shell().switchView("adac-update"));
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", loadOverview);

    if (els.btnDocsBack) els.btnDocsBack.addEventListener("click", () => shell().switchView("bank-adac"));
    if (els.btnDocsRescan) els.btnDocsRescan.addEventListener("click", rescanDocuments);
    if (els.btnUpdateBack) els.btnUpdateBack.addEventListener("click", () => shell().switchView("bank-adac"));
    if (els.btnUpdateRescan) els.btnUpdateRescan.addEventListener("click", rescanDocuments);

    if (els.txnsFilterKind) els.txnsFilterKind.addEventListener("change", renderTransactionsTable);
    if (els.txnsFilterQuery) {
      els.txnsFilterQuery.addEventListener("input", renderTransactionsTable);
    }

    if (els.filterImportant) els.filterImportant.addEventListener("change", loadDocuments);
    if (els.filterCategory) els.filterCategory.addEventListener("change", loadDocuments);
    if (els.filterQuery) {
      els.filterQuery.addEventListener("input", () => {
        clearTimeout(adacState.filterTimer);
        adacState.filterTimer = setTimeout(loadDocuments, 180);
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

  window.HomeOfficeAdac = {
    onActivateOverview() {
      loadOverview();
    },
    onActivateDocs() {
      loadDocuments();
    },
    onActivateUpdate() {
      if (!adacState.overview) {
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

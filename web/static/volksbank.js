/* Home-Office Banken · Volksbank Göppingen eG (Mehrere Konten, Karten, Dokumente & Update) */

(() => {
  "use strict";

  const CATEGORY_LABELS = {
    uebersicht: "Kontenübersicht",
    umsaetze: "Umsätze",
    darlehen: "Darlehen / Kredit",
    karten: "Karten",
    vertrag: "Vertrag",
    sonstiges: "Sonstiges",
  };

  const DOC_TYPE_LABELS = {
    kontenuebersicht: "Kontenübersicht",
    umsatzanzeige_pdf: "Umsatzanzeige (PDF)",
    umsatz_csv: "Umsatzexport (CSV)",
    darlehensunterlage: "Darlehensunterlage",
    kartenunterlage: "Kartenunterlage",
    sonstiges: "Sonstiges",
  };

  const vobaState = {
    overview: null,
    docsResp: null,
    selectedAccountId: null,
    selectedDocId: null,
    lastRescan: null,
    filterTimer: null,
  };

  const els = {
    // Nav badges
    navBadge: document.getElementById("nav-volksbank-badge"),
    navDocsCount: document.getElementById("nav-volksbank-docs-count"),

    // Overview
    title: document.getElementById("volksbank-overview-title"),
    subtitle: document.getElementById("volksbank-overview-subtitle"),
    kpis: document.getElementById("volksbank-overview-kpis"),
    accountsSubtitle: document.getElementById("volksbank-accounts-subtitle"),
    accountsWrap: document.getElementById("volksbank-accounts-wrap"),
    cardsWrap: document.getElementById("volksbank-cards-wrap"),
    detailsTitle: document.getElementById("volksbank-detail-title"),
    details: document.getElementById("volksbank-details-body"),
    btnGoDocs: document.getElementById("btn-volksbank-go-docs"),
    btnGoUpdate: document.getElementById("btn-volksbank-go-update"),
    btnRefresh: document.getElementById("btn-volksbank-refresh"),

    // Documents
    docsSubtitle: document.getElementById("volksbank-docs-subtitle"),
    docsList: document.getElementById("volksbank-docs-list"),
    docDetailTitle: document.getElementById("volksbank-doc-detail-title"),
    docDetails: document.getElementById("volksbank-doc-details-body"),
    docsSumShown: document.getElementById("volksbank-docs-sum-shown"),
    docsSumImportant: document.getElementById("volksbank-docs-sum-important"),
    docsSumTotal: document.getElementById("volksbank-docs-sum-total"),
    filterQuery: document.getElementById("volksbank-docs-filter-query"),
    filterAccount: document.getElementById("volksbank-docs-filter-account"),
    filterCategory: document.getElementById("volksbank-docs-filter-category"),
    filterImportant: document.getElementById("volksbank-docs-filter-important"),
    btnFilterReset: document.getElementById("btn-volksbank-docs-filter-reset"),
    btnDocsBack: document.getElementById("btn-volksbank-docs-back"),
    btnDocsRescan: document.getElementById("btn-volksbank-docs-rescan"),

    // Update
    updateBody: document.getElementById("volksbank-update-body"),
    updateDetails: document.getElementById("volksbank-update-details-body"),
    btnUpdateBack: document.getElementById("btn-volksbank-update-back"),
    btnUpdateRescan: document.getElementById("btn-volksbank-update-rescan"),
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
    return `${new Intl.NumberFormat("de-DE", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(Number(val))} %`;
  }

  function updateNavBadges(data) {
    if (!data) return;
    if (els.navBadge) {
      const accCount = (data.accounts || []).length || data.summary?.account_count || 0;
      els.navBadge.textContent = String(accCount);
    }
    if (els.navDocsCount) {
      const imp = data.important_documents ?? data.important_count ?? 0;
      const tot = data.total_documents ?? data.total_count ?? 0;
      els.navDocsCount.textContent = `${imp}/${tot}`;
    }
  }

  function syncAccountFilterOptions(accounts) {
    if (!els.filterAccount || !Array.isArray(accounts)) return;
    const current = els.filterAccount.value || "all";
    const { escapeHtml } = shell();
    const opts = [
      `<option value="all">Alle Konten</option>`,
      ...accounts.map(
        (a) =>
          `<option value="${escapeHtml(a.id)}">${escapeHtml(a.short_name || a.name)}</option>`
      ),
    ];
    els.filterAccount.innerHTML = opts.join("");
    if (accounts.some((a) => a.id === current)) {
      els.filterAccount.value = current;
    } else {
      els.filterAccount.value = "all";
    }
  }

  // ---------- API Loaders ----------

  async function loadOverview() {
    try {
      const data = await shell().apiJson("/api/banks/volksbank");
      vobaState.overview = data;
      updateNavBadges(data);
      syncAccountFilterOptions(data.accounts || []);
      renderOverview();
      renderUpdateView();
    } catch (err) {
      shell().setStatus("error", `Volksbank-Übersicht Fehler: ${err.message}`);
    }
  }

  async function loadDocuments() {
    try {
      const params = new URLSearchParams();
      if (els.filterImportant && els.filterImportant.checked) {
        params.set("important_only", "true");
      }
      const acc = els.filterAccount ? els.filterAccount.value : "all";
      if (acc && acc !== "all") params.set("account_id", acc);
      const cat = els.filterCategory ? els.filterCategory.value : "all";
      if (cat && cat !== "all") params.set("category", cat);
      const q = els.filterQuery ? els.filterQuery.value.trim() : "";
      if (q) params.set("q", q);

      const qs = params.toString();
      const data = await shell().apiJson(`/api/banks/volksbank/documents${qs ? `?${qs}` : ""}`);
      vobaState.docsResp = data;
      updateNavBadges({
        accounts: vobaState.overview?.accounts || data.accounts || [],
        important_count: data.important_count,
        total_count: data.total_count,
      });
      renderDocumentsList();
    } catch (err) {
      shell().setStatus("error", `Volksbank-Dokumente Fehler: ${err.message}`);
    }
  }

  async function rescanDocuments() {
    try {
      shell().setStatus("working", "Scanne Volksbank-Dokumentenordner (read-only) …");
      const res = await shell().apiJson("/api/banks/volksbank/documents/rescan", { method: "POST" });
      vobaState.lastRescan = res;
      shell().setStatus(
        "ready",
        `Volksbank-Scan abgeschlossen: ${res.added} neu, ${res.updated} aktualisiert, ${res.total_count} gesamt`
      );
      await loadOverview();
      await loadDocuments();
    } catch (err) {
      shell().setStatus("error", `Volksbank-Scan fehlgeschlagen: ${err.message}`);
    }
  }

  async function patchDocument(docId, patch) {
    try {
      const res = await shell().apiJson(
        `/api/banks/volksbank/documents/${encodeURIComponent(docId)}`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(patch),
        }
      );
      shell().setStatus("ready", "Volksbank-Dokument-Metadaten gespeichert");
      await loadDocuments();
      if (vobaState.overview) {
        vobaState.overview.important_documents = res.important_count;
        vobaState.overview.total_documents = res.total_count;
        updateNavBadges(vobaState.overview);
      }
      return res;
    } catch (err) {
      shell().setStatus("error", `Speichern fehlgeschlagen: ${err.message}`);
      return null;
    }
  }

  function openDocsForAccount(accountId) {
    if (els.filterAccount) {
      els.filterAccount.value = accountId || "all";
    }
    if (els.filterImportant) {
      els.filterImportant.checked = false;
    }
    shell().switchView("volksbank-dokumente");
  }

  // ---------- Render: Volksbank Overview ----------

  function renderOverview() {
    const d = vobaState.overview;
    if (!d || !els.kpis) return;
    const { escapeHtml, formatMoney, formatDate } = shell();
    const accounts = d.accounts || [];
    const summary = d.summary || {};

    const totalBal = Number(summary.total_balance_eur ?? 0);
    const assetsBal = Number(summary.assets_balance_eur ?? 0);
    const liabBal = Number(summary.liabilities_balance_eur ?? 0);
    const allCards = accounts.flatMap((acc) =>
      (acc.cards || []).map((c) => ({ ...c, account_name: acc.short_name || acc.name }))
    );

    if (els.title) els.title.textContent = `${d.name || "Volksbank"} · ${d.full_name || "Volksbank Göppingen eG"}`;
    if (els.subtitle) {
      els.subtitle.textContent = `${accounts.length} Konten · BIC ${d.bic || "GENODES1VGP"} · Stand ${formatDate(d.as_of_date)}`;
    }

    els.kpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Gesamtsaldo (${accounts.length} Konten)</span>
        <strong class="kpi-value ${totalBal >= 0 ? "amount-pos" : "amount-neg"}">${escapeHtml(formatMoney(totalBal, "EUR", false))}</strong>
        <span class="kpi-sub">Stand ${escapeHtml(formatDate(d.as_of_date))} ${escapeHtml(d.as_of_time || "")}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Guthaben (Giro + Sparen)</span>
        <strong class="kpi-value amount-pos">${escapeHtml(formatMoney(assetsBal, "EUR", false))}</strong>
        <span class="kpi-sub">GIROaktiv + KapitalSparen (Nadja)</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Darlehen (Wunschkredit)</span>
        <strong class="kpi-value amount-neg">${escapeHtml(formatMoney(liabBal, "EUR", false))}</strong>
        <span class="kpi-sub">Gemeinschaftskonto · Tilgung 700 €/M</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Karten</span>
        <strong class="kpi-value">${escapeHtml(String(allCards.length))}</strong>
        <span class="kpi-sub">Visa Debit (12/2030) · Maestro (12/2026)</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Wichtige Dokumente</span>
        <strong class="kpi-value">${escapeHtml(String(d.important_documents ?? 0))} / ${escapeHtml(String(d.total_documents ?? 0))}</strong>
        <span class="kpi-sub">${d.source_exists ? "Ordner verbunden (read-only)" : "Ordner nicht gefunden"}</span>
      </div>
    `;

    if (els.accountsSubtitle) {
      els.accountsSubtitle.textContent = `Kontenübersicht per ${formatDate(d.as_of_date)} · Konto anklicken für Details`;
    }

    if (!accounts.some((a) => a.id === vobaState.selectedAccountId)) {
      vobaState.selectedAccountId = accounts[0]?.id || null;
    }

    if (els.accountsWrap) {
      if (!accounts.length) {
        els.accountsWrap.innerHTML = `<div class="empty-state">Keine Konten hinterlegt.</div>`;
      } else {
        const rows = accounts
          .map((acc) => {
            const selected = acc.id === vobaState.selectedAccountId ? "selected" : "";
            const bal = Number(acc.balance_eur ?? 0);
            const balCls = bal >= 0 ? "amount-pos" : "amount-neg";
            const cardsBadge =
              acc.cards && acc.cards.length
                ? ` · <span class="pill pill-muted">${acc.cards.length} Karten</span>`
                : "";
            return `
              <tr class="${selected}" data-voba-acc="${escapeHtml(acc.id)}">
                <td>
                  <div class="acc-name-main">${escapeHtml(acc.name)}</div>
                  <div class="acc-name-sub"><code>${escapeHtml(acc.iban || "–")}</code>${cardsBadge}</div>
                </td>
                <td>
                  <div>${escapeHtml(acc.account_type_label || acc.account_type || "–")}</div>
                  <div class="acc-name-sub">${escapeHtml(acc.owner || "–")}</div>
                </td>
                <td>
                  <div>${escapeHtml(formatDate(acc.last_booking_date))}</div>
                  <div class="acc-name-sub">Letzte Buchung</div>
                </td>
                <td class="col-right">
                  <strong class="${balCls}">${escapeHtml(formatMoney(bal, acc.currency || "EUR", false))}</strong>
                </td>
              </tr>
            `;
          })
          .join("");

        els.accountsWrap.innerHTML = `
          <table class="accounts-table">
            <thead>
              <tr>
                <th>Konto / IBAN</th>
                <th>Typ / Inhaber</th>
                <th>Letzte Buchung</th>
                <th class="col-right">Kontostand</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        `;

        els.accountsWrap.querySelectorAll("tr[data-voba-acc]").forEach((row) => {
          row.addEventListener("click", () => {
            vobaState.selectedAccountId = row.getAttribute("data-voba-acc");
            els.accountsWrap.querySelectorAll("tr[data-voba-acc]").forEach((r) => {
              r.classList.toggle("selected", r.getAttribute("data-voba-acc") === vobaState.selectedAccountId);
            });
            const found = accounts.find((a) => a.id === vobaState.selectedAccountId);
            if (found) renderAccountDetails(found);
          });
        });
      }
    }

    if (els.cardsWrap) {
      if (!allCards.length) {
        els.cardsWrap.innerHTML = `<div class="empty-state">Keine Karten hinterlegt.</div>`;
      } else {
        const cardRows = allCards
          .map((c) => {
            const isExpiring = String(c.status || "").toLowerCase().includes("läuft ab");
            const pill = isExpiring
              ? `<span class="pill pill-warn">${escapeHtml(c.status)}</span>`
              : `<span class="pill pill-ok">${escapeHtml(c.status || "Aktiv")}</span>`;
            return `
              <tr>
                <td>
                  <div class="acc-name-main">${escapeHtml(c.card_type || "girocard")} · ${escapeHtml(c.co_badge || "–")}</div>
                  <div class="acc-name-sub">${escapeHtml(c.holder || "–")} · ${escapeHtml(c.account_name || "")}</div>
                </td>
                <td><code>${escapeHtml(c.card_id_masked || "–")}</code></td>
                <td><strong>${escapeHtml(c.valid_until || "–")}</strong></td>
                <td class="col-right">${pill}</td>
              </tr>
            `;
          })
          .join("");
        els.cardsWrap.innerHTML = `
          <table class="accounts-table">
            <thead>
              <tr>
                <th>Karte / Co-Badge</th>
                <th>Karten-ID</th>
                <th>Gültig bis</th>
                <th class="col-right">Status</th>
              </tr>
            </thead>
            <tbody>${cardRows}</tbody>
          </table>
        `;
      }
    }

    const activeAcc = accounts.find((a) => a.id === vobaState.selectedAccountId) || accounts[0];
    if (activeAcc) renderAccountDetails(activeAcc);
  }

  function renderAccountDetails(acc) {
    if (!els.details || !acc) return;
    const { escapeHtml, formatMoney, formatDate } = shell();
    const d = vobaState.overview || {};
    const bal = Number(acc.balance_eur ?? 0);
    const balCls = bal >= 0 ? "amount-pos" : "amount-neg";

    if (els.detailsTitle) {
      els.detailsTitle.textContent = `Volksbank · ${acc.short_name || acc.name}`;
    }

    let loanHtml = "";
    if (acc.loan) {
      const l = acc.loan;
      loanHtml = `
        <div class="detail-section">
          <h3>Darlehens-Konditionen</h3>
          <div class="kv-grid">
            <div class="kv-key">Auszahlung</div><div class="kv-val">${escapeHtml(formatMoney(l.original_amount_eur, "EUR", false))} am ${escapeHtml(formatDate(l.disbursement_date))}</div>
            <div class="kv-key">Bereits getilgt</div><div class="kv-val amount-pos">${escapeHtml(formatMoney(l.repaid_amount_eur, "EUR", false))} (${escapeHtml(formatPct(l.repaid_percent))})</div>
            <div class="kv-key">Monatl. Tilgung</div><div class="kv-val"><strong>${escapeHtml(formatMoney(l.monthly_repayment_eur, "EUR", false))}</strong></div>
            <div class="kv-key">Letzter Zinsabschluss</div><div class="kv-val">${escapeHtml(formatMoney(l.latest_interest_eur, "EUR", false))} (Gesamtrate ${escapeHtml(formatMoney(l.latest_total_rate_eur, "EUR", false))})</div>
            <div class="kv-key">Abbuchungskonto</div><div class="kv-val"><code>${escapeHtml(l.debit_account_iban || "–")}</code></div>
          </div>
        </div>
      `;
    }

    let cardsHtml = "";
    if (acc.cards && acc.cards.length) {
      const items = acc.cards
        .map((c) => {
          const isExp = String(c.status || "").toLowerCase().includes("läuft ab");
          const pill = isExp
            ? `<span class="pill pill-warn">${escapeHtml(c.status)}</span>`
            : `<span class="pill pill-ok">${escapeHtml(c.status || "Aktiv")}</span>`;
          return `
            <div class="placeholder-card" style="margin-bottom:8px;padding:10px 12px;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
                <strong>${escapeHtml(c.card_type)} · ${escapeHtml(c.co_badge)}</strong>
                ${pill}
              </div>
              <div class="acc-name-sub" style="margin-top:4px;">
                Karten-ID: <code>${escapeHtml(c.card_id_masked)}</code> · Gültig bis <strong>${escapeHtml(c.valid_until)}</strong> · ${escapeHtml(c.holder)}
              </div>
              ${c.notes ? `<div class="acc-name-sub" style="margin-top:2px;">${escapeHtml(c.notes)}</div>` : ""}
            </div>
          `;
        })
        .join("");
      cardsHtml = `
        <div class="detail-section">
          <h3>Zugehörige Karten (${acc.cards.length})</h3>
          ${items}
        </div>
      `;
    }

    const txns = acc.recent_transactions || [];
    let txnsHtml = "";
    if (txns.length) {
      const tRows = txns
        .map((t) => {
          const amt = Number(t.amount_eur ?? 0);
          const cls = amt >= 0 ? "amount-pos" : "amount-neg";
          return `
            <tr>
              <td>${escapeHtml(formatDate(t.booking_date))}</td>
              <td>
                <div class="acc-name-main">${escapeHtml(t.counterparty || "–")}</div>
                <div class="acc-name-sub">${escapeHtml(t.purpose || "")}</div>
              </td>
              <td class="col-right"><strong class="${cls}">${escapeHtml(formatMoney(amt, "EUR", false))}</strong></td>
            </tr>
          `;
        })
        .join("");
      txnsHtml = `
        <div class="detail-section">
          <h3>Letzte Buchungen (${txns.length})</h3>
          <table class="accounts-table">
            <thead>
              <tr>
                <th>Datum</th>
                <th>Beteiligter / Zweck</th>
                <th class="col-right">Betrag</th>
              </tr>
            </thead>
            <tbody>${tRows}</tbody>
          </table>
        </div>
      `;
    }

    els.details.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount ${balCls}">${escapeHtml(formatMoney(bal, acc.currency || "EUR", false))}</div>
          <div class="detail-counterparty-title">${escapeHtml(acc.name)}</div>
          <div class="subtitle">IBAN ${escapeHtml(acc.iban || "–")} · ${escapeHtml(acc.account_type_label || "–")}</div>
        </div>
        <div><span class="pill pill-ok">Aktiv</span></div>
      </div>

      ${acc.balance_note ? `<div class="detail-section"><p class="subtitle">ℹ ${escapeHtml(acc.balance_note)}</p></div>` : ""}

      <div class="detail-section">
        <h3>Konto-Stammdaten</h3>
        <div class="kv-grid">
          <div class="kv-key">Kontoinhaber</div><div class="kv-val">${escapeHtml(acc.owner || "–")}</div>
          <div class="kv-key">IBAN</div><div class="kv-val"><code>${escapeHtml(acc.iban || "–")}</code></div>
          <div class="kv-key">Kontonummer / BIC</div><div class="kv-val"><code>${escapeHtml(acc.account_number || "–")}</code> · <code>${escapeHtml(acc.bic || d.bic || "GENODES1VGP")}</code></div>
          <div class="kv-key">Stand / Letzte Buchung</div><div class="kv-val">${escapeHtml(formatDate(acc.as_of_date))} / ${escapeHtml(formatDate(acc.last_booking_date))}</div>
          ${acc.monthly_fee_eur ? `<div class="kv-key">Kontoführung</div><div class="kv-val">${escapeHtml(formatMoney(acc.monthly_fee_eur, "EUR", false))} / Monat</div>` : ""}
          <div class="kv-key">Dokumentenordner</div><div class="kv-val"><code>${escapeHtml(d.source_root || "–")}</code></div>
        </div>
        ${acc.notes ? `<p class="subtitle" style="margin-top:8px;">${escapeHtml(acc.notes)}</p>` : ""}
        <div class="btn-row" style="margin-top:12px;">
          <button type="button" class="btn btn-primary btn-sm" id="btn-voba-acc-docs">Dokumente zu ${escapeHtml(acc.short_name || acc.name)} →</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-voba-acc-update">Update-Bereich</button>
        </div>
      </div>

      ${loanHtml}
      ${cardsHtml}
      ${txnsHtml}
    `;

    const btnD = document.getElementById("btn-voba-acc-docs");
    const btnU = document.getElementById("btn-voba-acc-update");
    if (btnD) btnD.addEventListener("click", () => openDocsForAccount(acc.id));
    if (btnU) btnU.addEventListener("click", () => shell().switchView("volksbank-update"));
  }

  // ---------- Render: Volksbank Documents ----------

  function renderDocumentsList() {
    const resp = vobaState.docsResp;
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

    if (!docs.some((d) => d.doc_id === vobaState.selectedDocId)) {
      vobaState.selectedDocId = docs[0].doc_id;
    }

    const rows = docs
      .map((doc) => {
        const selected = doc.doc_id === vobaState.selectedDocId ? "selected" : "";
        const catLabel = CATEGORY_LABELS[doc.category] || doc.category || "Sonstiges";
        const typeLabel = DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type || "Dokument";
        const impPill = doc.important
          ? `<span class="pill pill-ok">★ Wichtig</span>`
          : `<span class="pill pill-muted">Archiv</span>`;
        const metaLine = [
          doc.doc_date ? formatDate(doc.doc_date) : "ohne Datum",
          doc.account_label || "Alle Konten",
          catLabel,
          typeLabel,
          doc.pages ? `${doc.pages} S.` : null,
          formatSize(doc.file_size),
        ]
          .filter(Boolean)
          .join(" · ");

        return `
          <tr class="${selected}" data-voba-doc="${escapeHtml(doc.doc_id)}">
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

    els.docsList.querySelectorAll("tr[data-voba-doc]").forEach((row) => {
      row.addEventListener("click", () => {
        vobaState.selectedDocId = row.getAttribute("data-voba-doc");
        els.docsList.querySelectorAll("tr[data-voba-doc]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-voba-doc") === vobaState.selectedDocId);
        });
        const found = docs.find((d) => d.doc_id === vobaState.selectedDocId);
        if (found) renderDocumentDetails(found);
      });
    });

    const active = docs.find((d) => d.doc_id === vobaState.selectedDocId) || docs[0];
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
    const isCsv = lowerName.endsWith(".csv");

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
    } else if (isCsv) {
      previewHtml = `
        <div class="placeholder-card">
          <h3>CSV-Umsatzexport</h3>
          <p>Datei <code>${escapeHtml(doc.filename)}</code> liegt im Volksbank-Ordner (read-only). Nutze „Original öffnen ↗“ zum Anzeigen oder Herunterladen.</p>
        </div>
      `;
    }

    els.docDetails.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-counterparty-title">${escapeHtml(doc.title || doc.filename)}</div>
          <div class="subtitle">${escapeHtml(doc.account_label || "Alle Konten")} · ${escapeHtml(catLabel)} · ${escapeHtml(typeLabel)} · ${escapeHtml(doc.doc_date ? formatDate(doc.doc_date) : "ohne Datum")}</div>
        </div>
        <div>
          <button type="button" class="btn ${doc.important ? "btn-primary" : "btn-secondary"} btn-sm" id="btn-voba-toggle-important">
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
          <div class="kv-key">Konto / IBAN</div><div class="kv-val">${escapeHtml(doc.account_label || "Alle Konten")}${doc.iban ? ` · <code>${escapeHtml(doc.iban)}</code>` : ""}</div>
          <div class="kv-key">Größe / Seiten</div><div class="kv-val">${escapeHtml(formatSize(doc.file_size))}${doc.pages ? ` · ${doc.pages} Seiten` : ""}</div>
          <div class="kv-key">SHA-256</div><div class="kv-val"><code style="font-size:11px;">${escapeHtml((doc.sha256 || "").slice(0, 16))}…</code></div>
        </div>
        <div class="btn-row" style="margin-top:10px;">
          ${doc.exists && doc.api_url ? `<a class="btn btn-primary btn-sm" href="${escapeHtml(doc.api_url)}" target="_blank" rel="noopener">Original öffnen ↗</a>` : ""}
        </div>
      </div>

      <div class="detail-section">
        <h3>Eigene Notiz (nur lokal in Home-Office gespeichert)</h3>
        <textarea id="voba-doc-notes-input" rows="2" style="width:100%;margin-bottom:8px;" placeholder="Notiz zu diesem Dokument …">${escapeHtml(doc.notes || "")}</textarea>
        <div class="btn-row">
          <button type="button" class="btn btn-secondary btn-sm" id="btn-voba-save-notes">Notiz speichern</button>
        </div>
      </div>

      ${previewHtml}
    `;

    const btnImp = document.getElementById("btn-voba-toggle-important");
    if (btnImp) {
      btnImp.addEventListener("click", () => {
        patchDocument(doc.doc_id, { important: !doc.important });
      });
    }
    const btnNotes = document.getElementById("btn-voba-save-notes");
    if (btnNotes) {
      btnNotes.addEventListener("click", () => {
        const input = document.getElementById("voba-doc-notes-input");
        patchDocument(doc.doc_id, { notes: input ? input.value : "" });
      });
    }
  }

  // ---------- Render: Volksbank Update ----------

  function renderUpdateView() {
    const d = vobaState.overview;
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
          <h3>Update-Funktionen für Volksbank Göppingen eG</h3>
          <span class="subtitle">Weitere Automatisierungen folgen später</span>
        </div>
        ${cards || `<div class="placeholder-card"><h3>Update folgt später</h3><p>Hier werden künftig Funktionen zum Aktualisieren der Volksbank-Konten und CSV-Umsätze ergänzt.</p></div>`}
      </div>
    `;

    if (els.updateDetails) {
      const scan = vobaState.lastRescan;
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
        : `<p class="subtitle">Noch kein manueller Ordner-Scan in dieser Sitzung gestartet. Nutze „↻ Ordner scannen“, um neue Dateien aus <code>${escapeHtml(d?.source_root || "D:\\Users\\Sachindra\\Documents\\Banken\\Volksbank-Goeppingen")}</code> read-only aufzunehmen.</p>`;

      els.updateDetails.innerHTML = `
        <div class="detail-section">
          <h3>Dokumentenordner-Sync (Read-Only)</h3>
          ${scanHtml}
          <div class="btn-row" style="margin-top:12px;">
            <button type="button" class="btn btn-primary btn-sm" id="btn-voba-upd-det-rescan">↻ Ordner jetzt scannen</button>
            <button type="button" class="btn btn-secondary btn-sm" id="btn-voba-upd-det-docs">Zu den Dokumenten →</button>
          </div>
        </div>
        <div class="detail-section">
          <h3>Hinweis zum Datenschutz &amp; Schreibschutz</h3>
          <p class="subtitle">Originaldateien unter <code>${escapeHtml(d?.source_root || "D:\\Users\\Sachindra\\Documents\\Banken\\Volksbank-Goeppingen")}</code> werden niemals verändert, umbenannt oder gelöscht. Alle Metadaten und Kontostände liegen ausschließlich unter <code>data/banken/</code>.</p>
        </div>
      `;
      const btnR = document.getElementById("btn-voba-upd-det-rescan");
      const btnD = document.getElementById("btn-voba-upd-det-docs");
      if (btnR) btnR.addEventListener("click", rescanDocuments);
      if (btnD) btnD.addEventListener("click", () => shell().switchView("volksbank-dokumente"));
    }
  }

  // ---------- Event Wiring ----------

  function init() {
    if (els.btnGoDocs) els.btnGoDocs.addEventListener("click", () => shell().switchView("volksbank-dokumente"));
    if (els.btnGoUpdate) els.btnGoUpdate.addEventListener("click", () => shell().switchView("volksbank-update"));
    if (els.btnRefresh) els.btnRefresh.addEventListener("click", loadOverview);

    if (els.btnDocsBack) els.btnDocsBack.addEventListener("click", () => shell().switchView("bank-volksbank"));
    if (els.btnDocsRescan) els.btnDocsRescan.addEventListener("click", rescanDocuments);
    if (els.btnUpdateBack) els.btnUpdateBack.addEventListener("click", () => shell().switchView("bank-volksbank"));
    if (els.btnUpdateRescan) els.btnUpdateRescan.addEventListener("click", rescanDocuments);

    if (els.filterImportant) els.filterImportant.addEventListener("change", loadDocuments);
    if (els.filterAccount) els.filterAccount.addEventListener("change", loadDocuments);
    if (els.filterCategory) els.filterCategory.addEventListener("change", loadDocuments);
    if (els.filterQuery) {
      els.filterQuery.addEventListener("input", () => {
        clearTimeout(vobaState.filterTimer);
        vobaState.filterTimer = setTimeout(loadDocuments, 180);
      });
    }
    if (els.btnFilterReset) {
      els.btnFilterReset.addEventListener("click", () => {
        if (els.filterQuery) els.filterQuery.value = "";
        if (els.filterAccount) els.filterAccount.value = "all";
        if (els.filterCategory) els.filterCategory.value = "all";
        if (els.filterImportant) els.filterImportant.checked = false;
        loadDocuments();
      });
    }

    // Initial badge load
    loadOverview();
  }

  window.HomeOfficeVolksbank = {
    onActivateOverview() {
      loadOverview();
    },
    onActivateDocs() {
      if (!vobaState.overview) {
        loadOverview().then(loadDocuments);
      } else {
        loadDocuments();
      }
    },
    onActivateUpdate() {
      if (!vobaState.overview) {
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

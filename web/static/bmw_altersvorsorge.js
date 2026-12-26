/* Home-Office BMW Altersvorsorge (Alterskapital, Zusatzvorsorge & VIFA Pensionsfonds BML AVWL) */

(() => {
  "use strict";

  const bmwState = {
    overview: null,
  };

  const els = {
    navBadge: document.getElementById("nav-bmw-altersvorsorge-badge"),

    title: document.getElementById("bmw-overview-title"),
    subtitle: document.getElementById("bmw-overview-subtitle"),
    kpis: document.getElementById("bmw-overview-kpis"),
    accountsWrap: document.getElementById("bmw-accounts-wrap"),
    history: document.getElementById("bmw-history-wrap"),
    detailsBody: document.getElementById("bmw-details-body"),
    btnQuickRefresh: document.getElementById("btn-bmw-quick-refresh"),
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

  function formatPercent(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return `${new Intl.NumberFormat("de-DE", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(Number(val))} %`;
  }

  function formatUnits(val, digits = 2) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return new Intl.NumberFormat("de-DE", {
      minimumFractionDigits: digits,
      maximumFractionDigits: 3,
    }).format(Number(val));
  }

  async function loadOverview() {
    try {
      const data = await shell().apiJson("/api/versicherungen/bmw-altersvorsorge");
      bmwState.overview = data;
      updateNavBadges(data);
      return data;
    } catch {
      return null;
    }
  }

  function updateNavBadges(data) {
    if (!data || !els.navBadge) return;
    const latest = data.latest || {};
    const values = latest.values || {};
    els.navBadge.textContent =
      values.total_balance_eur !== null && values.total_balance_eur !== undefined
        ? formatCompactEur(values.total_balance_eur)
        : `${data.snapshot_count || 0}`;
  }

  function renderOverview() {
    const data = bmwState.overview;
    if (!data) return;
    const { escapeHtml, formatMoney } = shell();
    const latest = data.latest || null;
    const contract = (latest && latest.contract) || {};
    const fields = contract.fields || {};
    const values = (latest && latest.values) || {};
    const accounts = (latest && latest.accounts) || [];
    const statements = (latest && latest.kontoauszuege) || [];

    const personalNo = contract.personal_number || "–";
    if (els.title) {
      els.title.textContent =
        personalNo !== "–" ? `BMW Altersvorsorge · Personalnr. ${personalNo}` : "BMW Altersvorsorge · Übersicht";
    }
    if (els.subtitle) {
      const asOf = values.as_of_date ? `BMW Stand ${values.as_of_date}` : "Betriebliche Altersvorsorge (bAV)";
      const vifaAsOf = values.vifa_as_of_date ? ` · VIFA Stand ${values.vifa_as_of_date}` : "";
      els.subtitle.textContent = `${asOf}${vifaAsOf}`;
    }

    if (!latest) {
      els.kpis.innerHTML = `<div class="empty-state">Noch kein BMW-Altersvorsorge-Snapshot gespeichert.</div>`;
      if (els.accountsWrap) els.accountsWrap.innerHTML = "";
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

    const maturityDate = values.assumed_maturity_date || "31.12.2026";
    const perfClass = Number(values.total_performance_eur ?? 0) >= 0 ? "amount-pos" : "amount-neg";

    els.kpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Gesamtguthaben (3 Bausteine)</span>
        <strong class="kpi-value amount-pos">${escapeHtml(formatMoney(values.total_balance_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">BMW ${escapeHtml(formatMoney(values.bmw_direct_balance_eur ?? 0, "EUR"))} + VIFA ${escapeHtml(formatMoney(values.vifa_balance_eur ?? 0, "EUR"))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Einzahlungen gesamt</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.total_contributions_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Laufend: ${escapeHtml(formatMoney(values.alterskapital_monthly_contribution_eur ?? 0, "EUR"))}/Monat (Alterskapital)</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Wertentwicklung gesamt</span>
        <strong class="kpi-value ${perfClass}">${escapeHtml(formatMoney(values.total_performance_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Ø Rendite BMW: ${escapeHtml(formatPercent(values.alterskapital_return_percent))} / ${escapeHtml(formatPercent(values.zusatzvorsorge_return_percent))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Garantieleistung gesamt</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.total_guaranteed_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">BMW zum ${escapeHtml(maturityDate)} + VIFA Mindestleistung</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">BMW Alterskapital</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.alterskapital_balance_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Einzahlungen ${escapeHtml(formatMoney(values.alterskapital_contributions_eur ?? 0, "EUR"))} · Garantie ${escapeHtml(formatMoney(values.alterskapital_guaranteed_eur ?? 0, "EUR"))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Zusatzvorsorge &amp; VIFA AVWL</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.zusatzvorsorge_balance_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">VIFA AVWL: ${escapeHtml(formatMoney(values.vifa_balance_eur ?? 0, "EUR"))} (${escapeHtml(formatMoney(values.vifa_monthly_pension_current_eur ?? 0, "EUR"))}/Mon.)</span>
      </div>
    `;

    // Bausteine / Konten im Überblick
    if (els.accountsWrap && accounts.length) {
      const accRows = accounts
        .map((acc) => {
          const fund = acc.fund || {};
          const fundLine = fund.name
            ? `${fund.name}${fund.isin ? ` (${fund.isin})` : ""}`
            : "–";
          const unitsLine =
            fund.units !== null && fund.units !== undefined
              ? `${formatUnits(fund.units)} Ant. @ ${formatMoney(fund.price_eur, "EUR")}`
              : "";
          const noteHtml = acc.notes
            ? `<div class="acc-name-sub" style="margin-top:2px;">${escapeHtml(acc.notes)}</div>`
            : "";
          return `
            <tr>
              <td>
                <strong>${escapeHtml(acc.name || "–")}</strong>
                <div class="acc-name-sub">${escapeHtml(acc.provider_entity || "")}${acc.reference ? ` · Nr. ${escapeHtml(acc.reference)}` : ""}</div>
                ${noteHtml}
              </td>
              <td>
                <div>${escapeHtml(acc.as_of_date || "–")}</div>
                <div class="acc-name-sub">${escapeHtml(acc.statement_date || "")}</div>
              </td>
              <td class="col-right">${escapeHtml(formatMoney(acc.contributions_eur, "EUR"))}</td>
              <td class="col-right">${escapeHtml(formatMoney(acc.performance_eur, "EUR"))}${acc.return_percent !== null && acc.return_percent !== undefined ? `<div class="acc-name-sub">${escapeHtml(formatPercent(acc.return_percent))} p.a.</div>` : ""}</td>
              <td class="col-right"><strong>${escapeHtml(formatMoney(acc.balance_eur, "EUR"))}</strong></td>
              <td class="col-right">${escapeHtml(formatMoney(acc.guaranteed_eur, "EUR"))}</td>
              <td>
                <div>${escapeHtml(fundLine)}</div>
                <div class="acc-name-sub">${escapeHtml(unitsLine)}</div>
              </td>
            </tr>
          `;
        })
        .join("");

      els.accountsWrap.innerHTML = `
        <div class="card card-table" style="margin-bottom:16px;">
          <div class="card-header-inline">
            <span class="card-title">Bausteine &amp; Depots im Überblick</span>
            <span class="subtitle">${accounts.length} Versorgungsbausteine · Bruttowerte</span>
          </div>
          <div class="accounts-table-inline">
            <table class="accounts-table">
              <thead>
                <tr>
                  <th>Baustein</th>
                  <th>Stichtag</th>
                  <th class="col-right">Einzahlungen</th>
                  <th class="col-right">Wertentw.</th>
                  <th class="col-right">Guthaben</th>
                  <th class="col-right">Garantie</th>
                  <th>Fonds / Anteile</th>
                </tr>
              </thead>
              <tbody>${accRows}</tbody>
            </table>
          </div>
        </div>
      `;
    } else if (els.accountsWrap) {
      els.accountsWrap.innerHTML = "";
    }

    // Historie der Kontoauszüge
    if (statements.length) {
      const sorted = [...statements].sort(
        (a, b) => Number(b.year || 0) - Number(a.year || 0) || String(a.account || "").localeCompare(String(b.account || ""))
      );
      const rows = sorted
        .map((s) => {
          const pdfLink = s.source_pdf
            ? ` · <a href="/api/versicherungen/bmw-altersvorsorge/documents/${encodeURIComponent(s.source_pdf)}" target="_blank" rel="noopener">PDF ↗</a>`
            : "";
          const noteHtml = s.notes
            ? `<div class="acc-name-sub" style="margin-top:2px;">${escapeHtml(s.notes)}</div>`
            : "";
          return `
            <tr>
              <td>
                <strong>${escapeHtml(s.as_of_date || String(s.year || "–"))}</strong>
                <div class="acc-name-sub">${escapeHtml(s.statement_date || "")}${pdfLink}</div>
              </td>
              <td>
                <strong>${escapeHtml(s.account || "–")}</strong>
                ${noteHtml}
              </td>
              <td class="col-right">${escapeHtml(formatMoney(s.contributions_eur, "EUR"))}</td>
              <td class="col-right">${escapeHtml(formatMoney(s.performance_eur, "EUR"))}<div class="acc-name-sub">${escapeHtml(formatPercent(s.return_percent))}</div></td>
              <td class="col-right"><strong>${escapeHtml(formatMoney(s.balance_eur, "EUR"))}</strong></td>
              <td class="col-right">${escapeHtml(formatMoney(s.guaranteed_eur, "EUR"))}</td>
              <td class="col-right">
                <div>${escapeHtml(s.fund_name || "–")}</div>
                <div class="acc-name-sub">${s.units !== null && s.units !== undefined ? `${escapeHtml(formatUnits(s.units))} @ ${escapeHtml(formatMoney(s.price_eur, "EUR"))}` : ""}</div>
              </td>
            </tr>
          `;
        })
        .join("");

      const years = sorted.map((s) => Number(s.year || 0)).filter(Boolean);
      const yearSpan = years.length ? `${Math.min(...years)}–${Math.max(...years)}` : "";

      els.history.innerHTML = `
        <div class="card card-table">
          <div class="card-header-inline">
            <span class="card-title">Entwicklung laut Kontoauszügen (${escapeHtml(yearSpan)})</span>
            <span class="subtitle">${sorted.length} Einträge · neueste zuerst</span>
          </div>
          <div class="accounts-table-inline">
            <table class="accounts-table">
              <thead>
                <tr>
                  <th>Stichtag</th>
                  <th>Baustein</th>
                  <th class="col-right">Einzahlungen</th>
                  <th class="col-right">Wertentw.</th>
                  <th class="col-right">Guthaben</th>
                  <th class="col-right">Garantie</th>
                  <th class="col-right">Fonds / Kurs</th>
                </tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </div>
        </div>
      `;
    } else {
      els.history.innerHTML = "";
    }

    const kv = (k, v) =>
      v ? `<div class="detail-kv"><span class="k">${escapeHtml(k)}</span><span class="v">${escapeHtml(v)}</span></div>` : "";

    const akAcc = accounts.find((a) => a.id === "alterskapital") || {};
    const akBreak = akAcc.contributions_breakdown || {};
    const vifaAcc = accounts.find((a) => a.id === "vifa-avwl") || {};

    els.detailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount amount-pos">${escapeHtml(formatMoney(values.total_balance_eur ?? 0, "EUR"))}</div>
          <div class="detail-counterparty-title">BMW Altersvorsorge · Personalnr. ${escapeHtml(personalNo)}</div>
          <div class="subtitle">Gesamtguthaben über 3 Bausteine · BMW Stand ${escapeHtml(values.as_of_date || "–")} · VIFA Stand ${escapeHtml(values.vifa_as_of_date || "–")}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Allgemeine Vertragsdaten</h3>
        ${kv("Personalnummer", fields["Personalnummer"] || personalNo)}
        ${kv("Versorgungsnummer VIFA", fields["Versorgungsnummer VIFA"] || contract.vifa_policy_number)}
        ${kv("Arbeitgeber", fields["Arbeitgeber"])}
        ${kv("Versorgungsberechtigter", fields["Versorgungsberechtigter"])}
        ${kv("Bausteine", fields["Bausteine"])}
        ${kv("Angenommenes Laufzeitende (BMW)", fields["Angenommenes Laufzeitende (BMW)"])}
        ${kv("Planmäßiger Rentenbeginn (VIFA)", fields["Planmäßiger Rentenbeginn (VIFA)"])}
        ${kv("Laufender Beitrag", fields["Laufender Beitrag (Alterskapital 2025)"])}
      </div>

      <div class="detail-section">
        <h3>Einzahlungen BMW Alterskapital (Stand ${escapeHtml(values.as_of_date || "–")})</h3>
        ${kv("Grundbeitrag", formatMoney(akBreak.grundbeitrag_eur, "EUR"))}
        ${kv("Arbeitnehmerbeitrag", formatMoney(akBreak.arbeitnehmerbeitrag_eur, "EUR"))}
        ${kv("Zusatzbeitrag Arbeitgeber", formatMoney(akBreak.zusatzbeitrag_arbeitgeber_eur, "EUR"))}
        ${kv("Einzahlungen gesamt", formatMoney(values.alterskapital_contributions_eur, "EUR"))}
        ${kv("Guthaben / Garantie", `${formatMoney(values.alterskapital_balance_eur, "EUR")} / ${formatMoney(values.alterskapital_guaranteed_eur, "EUR")}`)}
      </div>

      <div class="detail-section">
        <h3>VIFA Pensionsfonds BML AVWL (Stand ${escapeHtml(values.vifa_as_of_date || "–")})</h3>
        ${kv("Gesamtbeiträge (Mindestleistung)", formatMoney(values.vifa_contributions_eur, "EUR"))}
        ${kv("Versorgungskapital", formatMoney(values.vifa_balance_eur, "EUR"))}
        ${kv("Monatliche Rente (Mindestleistung)", `${formatMoney(values.vifa_monthly_pension_guaranteed_eur, "EUR")} / Monat`)}
        ${kv("Monatliche Rente (Kapital)", `${formatMoney(values.vifa_monthly_pension_current_eur, "EUR")} / Monat`)}
        ${kv("Verwaltungskosten (12 Mon.)", vifaAcc.admin_costs_12m_eur !== undefined ? formatMoney(vifaAcc.admin_costs_12m_eur, "EUR") : "")}
      </div>

      <div class="detail-section">
        <h3>Steuer- &amp; Sozialversicherungshinweise</h3>
        ${kv("BMW Alterskapital / Zusatzvorsorge", fields["Steuerhinweis BMW"])}
        ${kv("VIFA Pensionsfonds", fields["Steuerhinweis VIFA"])}
      </div>

      <div class="detail-section">
        <h3>Kontakt &amp; Portale</h3>
        ${kv("BMW Altersvorsorge-Team", fields["BMW Altersvorsorge-Team"])}
        ${kv("VIFA Pensionsfonds AG", fields["VIFA Pensionsfonds AG"])}
      </div>

      <div class="detail-section">
        <h3>Lokale Dokumente &amp; Snapshots</h3>
        ${kv("Dokument-Ordner", data.source_root || "–")}
        ${kv("Dateien im Ordner", String(data.local_document_count ?? 0))}
        ${kv("Erfasste Kontoauszüge", String(statements.length))}
        ${kv("Aktuelle Snapshot-Datei", latest.file || "–")}
        ${
          (data.documents || []).length
            ? `<div style="margin-top:8px;">${(data.documents || [])
                .map(
                  (d) =>
                    `<div class="detail-kv"><span class="k">${escapeHtml(d.doc_date || "–")}</span><span class="v"><a href="${escapeHtml(d.api_url || `/api/versicherungen/bmw-altersvorsorge/documents/${encodeURIComponent(d.filename || "")}`)}" target="_blank" rel="noopener">${escapeHtml(d.filename || d.title || "PDF")} ↗</a></span></div>`
                )
                .join("")}</div>`
            : ""
        }
      </div>
    `;
  }

  function init() {
    if (els.btnQuickRefresh) {
      els.btnQuickRefresh.addEventListener("click", async () => {
        await loadOverview();
        renderOverview();
      });
    }
    loadOverview();
  }

  window.HomeOfficeBmwAltersvorsorge = {
    async onActivateOverview() {
      await loadOverview();
      renderOverview();
    },
    async refresh() {
      await loadOverview();
      renderOverview();
    },
  };

  init();
})();

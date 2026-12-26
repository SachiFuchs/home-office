/* Home-Office Allianz Direktversicherung (Vertragsdaten, Kennzahlen & Standmitteilungen 2018–2026) */

(() => {
  "use strict";

  const azState = {
    overview: null,
  };

  const els = {
    navBadge: document.getElementById("nav-allianz-badge"),

    title: document.getElementById("az-overview-title"),
    subtitle: document.getElementById("az-overview-subtitle"),
    kpis: document.getElementById("az-overview-kpis"),
    history: document.getElementById("az-history-wrap"),
    detailsBody: document.getElementById("az-details-body"),
    btnQuickRefresh: document.getElementById("btn-az-quick-refresh"),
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
      const data = await shell().apiJson("/api/versicherungen/allianz");
      azState.overview = data;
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
      values.guaranteed_maturity_value_eur !== null && values.guaranteed_maturity_value_eur !== undefined
        ? formatCompactEur(values.guaranteed_maturity_value_eur)
        : `${data.snapshot_count || 0}`;
  }

  function renderOverview() {
    const data = azState.overview;
    if (!data) return;
    const { escapeHtml, formatMoney } = shell();
    const latest = data.latest || null;
    const contract = (latest && latest.contract) || {};
    const fields = contract.fields || {};
    const values = (latest && latest.values) || {};
    const statements = (latest && latest.standmitteilungen) || [];

    const policyNo = contract.policy_number || "–";
    if (els.title) {
      els.title.textContent = policyNo !== "–" ? `Allianz · Vertrag ${policyNo}` : "Allianz · Übersicht";
    }
    if (els.subtitle) {
      const prod = contract.product_name || "Direktversicherung (bAV)";
      const asOf = values.as_of_date ? ` · Stand ${values.as_of_date}` : "";
      els.subtitle.textContent = `${prod}${asOf}`;
    }

    if (!latest) {
      els.kpis.innerHTML = `<div class="empty-state">Noch keine Allianz-Standmitteilung gespeichert.</div>`;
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

    const maturityDate = values.maturity_date || fields["Ablaufdatum"] || "01.12.2028";
    const surrenderDate = values.surrender_date ? `Zum ${values.surrender_date}` : "Aktuell";

    els.kpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Erreichtes garant. Kapital</span>
        <strong class="kpi-value amount-pos">${escapeHtml(formatMoney(values.guaranteed_maturity_value_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Ablauf ${escapeHtml(maturityDate)} · 4,00 % Garantiezins</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Mögliche Gesamtleistung</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.possible_maturity_value_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Unverbindl. inkl. Schlussüberschuss &amp; BWR</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Rückkaufswert (Kündigung)</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.surrender_value_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">${escapeHtml(surrenderDate)} · bAV eingeschränkt</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Garantiekapital + Überschuss</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.guaranteed_capital_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">+ ${escapeHtml(formatMoney(values.accumulated_surplus_eur ?? 0, "EUR"))} lauf. Überschuss</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Beitragsfreistellung</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.paid_up_maturity_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Garantiert zum ${escapeHtml(maturityDate)}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Todesfallleistung (Gesamt)</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.death_total_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">Beitrag: ${escapeHtml(formatMoney(values.annual_contribution_eur ?? 0, "EUR"))}/Jahr</span>
      </div>
    `;

    // Standmitteilungen-Historie (neueste zuerst)
    if (statements.length) {
      const sorted = [...statements].sort((a, b) => Number(b.year || 0) - Number(a.year || 0));
      const rows = sorted
        .map((s) => {
          const buTxt =
            s.annual_bu_contribution_eur && Number(s.annual_bu_contribution_eur) > 0
              ? `LV ${formatMoney(s.annual_life_contribution_eur, "EUR")} + BU ${formatMoney(s.annual_bu_contribution_eur, "EUR")}`
              : `LV ${formatMoney(s.annual_life_contribution_eur ?? s.annual_contribution_eur, "EUR")}`;
          const noteHtml = s.notes
            ? `<div class="acc-name-sub" style="margin-top:2px;">${escapeHtml(s.notes)}</div>`
            : "";
          const pdfLinkHtml = s.pdf_filename
            ? ` <a href="/api/versicherungen/allianz/file/${encodeURIComponent(s.pdf_filename)}" target="_blank" rel="noopener" class="account-link-btn" style="margin-left:6px;">PDF ↗</a>`
            : "";
          return `
            <tr>
              <td>
                <strong>${escapeHtml(s.as_of_date || String(s.year || "–"))}</strong>${pdfLinkHtml}
                <div class="acc-name-sub">${escapeHtml(s.statement_date || "")}</div>
                ${noteHtml}
              </td>
              <td class="col-right"><strong>${escapeHtml(formatMoney(s.guaranteed_maturity_value_eur, "EUR"))}</strong><div class="acc-name-sub">${escapeHtml(formatMoney(s.guaranteed_capital_eur, "EUR"))} + ${escapeHtml(formatMoney(s.accumulated_surplus_eur, "EUR"))}</div></td>
              <td class="col-right">${escapeHtml(formatMoney(s.possible_maturity_value_eur, "EUR"))}</td>
              <td class="col-right">${escapeHtml(formatMoney(s.paid_up_maturity_eur, "EUR"))}</td>
              <td class="col-right">${escapeHtml(formatMoney(s.surrender_value_eur, "EUR"))}<div class="acc-name-sub">${escapeHtml(s.surrender_date || "")}</div></td>
              <td class="col-right">${escapeHtml(formatMoney(s.death_total_eur, "EUR"))}</td>
              <td class="col-right"><div class="acc-name-sub">${escapeHtml(buTxt)}</div></td>
            </tr>
          `;
        })
        .join("");

      els.history.innerHTML = `
        <div class="card card-table">
          <div class="card-header-inline">
            <span class="card-title">Entwicklung laut Standmitteilungen (${sorted[sorted.length - 1].year}–${sorted[0].year})</span>
            <span class="subtitle">${sorted.length} Jahrgänge · neueste zuerst</span>
          </div>
          <div class="accounts-table-inline">
            <table class="accounts-table">
              <thead>
                <tr>
                  <th>Stand</th>
                  <th class="col-right">Garant. Kapital (Ablauf)</th>
                  <th class="col-right">Mögl. Gesamtleistung</th>
                  <th class="col-right">Beitragsfrei</th>
                  <th class="col-right">Rückkaufswert</th>
                  <th class="col-right">Tod (Gesamt)</th>
                  <th class="col-right">Beitrag/Jahr</th>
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

    els.detailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount amount-pos">${escapeHtml(formatMoney(values.guaranteed_maturity_value_eur ?? 0, "EUR"))}</div>
          <div class="detail-counterparty-title">Allianz Direktversicherung · Nr. ${escapeHtml(policyNo)}</div>
          <div class="subtitle">Erreichtes garantiertes Kapital zum ${escapeHtml(maturityDate)} · Stand ${escapeHtml(values.as_of_date || "–")} (${escapeHtml(values.statement_date || "")})</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Allgemeine Vertragsdaten</h3>
        ${kv("Versicherungsnummer", fields["Versicherungsnummer"] || policyNo)}
        ${kv("Produkt", fields["Produkt"])}
        ${kv("Versicherungsnehmer", fields["Versicherungsnehmer"])}
        ${kv("Versicherte Person", fields["Versicherte Person"])}
        ${kv("Versicherungsbeginn", fields["Versicherungsbeginn"])}
        ${kv("Ablaufdatum", fields["Ablaufdatum"] ? `${fields["Ablaufdatum"]} (Alter ${fields["Alter bei Ablauf"] || "65 Jahre"})` : "")}
        ${kv("Garantiezins", fields["Garantiezins"])}
        ${kv("Jährlicher Beitrag", fields["Jährlicher Beitrag"])}
        ${kv("Zusatzversicherung BU", fields["Zusatzversicherung BU"])}
      </div>

      <div class="detail-section">
        <h3>Leistungsaufschlüsselung (Stand ${escapeHtml(values.as_of_date || "–")})</h3>
        ${kv("Garantiekapital", formatMoney(values.guaranteed_capital_eur, "EUR"))}
        ${kv("Erreichte Beteiligung am lauf. Überschuss", `+ ${formatMoney(values.accumulated_surplus_eur, "EUR")}`)}
        ${kv("Erreichtes garantiertes Kapital", formatMoney(values.guaranteed_maturity_value_eur, "EUR"))}
        ${kv("Mögliche Gesamtleistung bei Ablauf", formatMoney(values.possible_maturity_value_eur, "EUR"))}
        ${kv("Tod: Schlussüberschussanteil", `+ ${formatMoney(values.death_terminal_bonus_eur, "EUR")}`)}
        ${kv("Tod: Beteiligung Bewertungsreserven", `+ ${formatMoney(values.death_valuation_reserves_eur, "EUR")}`)}
        ${kv("Tod: Gesamtkapital", formatMoney(values.death_total_eur, "EUR"))}
        ${kv("Beitragsfreistellung (Ablauf)", formatMoney(values.paid_up_maturity_eur, "EUR"))}
        ${kv(`Rückkaufswert (${values.surrender_date || "Kündigung"})`, `${formatMoney(values.surrender_value_eur, "EUR")} (inkl. BWR ${formatMoney(values.surrender_valuation_reserves_eur, "EUR")})`)}
      </div>

      <div class="detail-section">
        <h3>Steuer- &amp; bAV-Hinweise</h3>
        ${kv("Besteuerung Beiträge", fields["Besteuerung Beiträge"])}
        ${kv("Auszahlung (Altvertrag vor 2005)", fields["Steuerhinweis Auszahlung"])}
        ${kv("Kranken-/Pflegeversicherung", fields["Kranken-/Pflegeversicherung"])}
        ${kv("Betriebsrentenrecht", fields["Betriebsrentenrecht"])}
      </div>

      <div class="detail-section">
        <h3>Betreuer &amp; Kontakt</h3>
        ${kv("Betreuer", fields["Betreuer"])}
        ${kv("Telefon Betreuer", fields["Betreuer Telefon"])}
        ${kv("Allianz Kunden-Service", fields["Allianz Service"])}
      </div>

      <div class="detail-section">
        <h3>Lokale Dokumente &amp; Snapshots</h3>
        ${kv("Dokument-Ordner", data.source_root || "–")}
        ${kv("Dateien im Ordner", String(data.local_document_count ?? 0))}
        ${kv("Erfasste Standmitteilungen", String(statements.length))}
        ${kv("Aktuelle Snapshot-Datei", latest.file || "–")}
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

  window.HomeOfficeAllianz = {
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

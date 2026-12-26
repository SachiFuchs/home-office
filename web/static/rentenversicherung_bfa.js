/* Home-Office Rentenversicherung (BfA / Deutsche Rentenversicherung – Renteninformationen & Kennzahlen) */

(() => {
  "use strict";

  const rvState = {
    overview: null,
  };

  const els = {
    navBadge: document.getElementById("nav-rentenversicherung-bfa-badge"),

    title: document.getElementById("rv-overview-title"),
    subtitle: document.getElementById("rv-overview-subtitle"),
    kpis: document.getElementById("rv-overview-kpis"),
    history: document.getElementById("rv-history-wrap"),
    detailsBody: document.getElementById("rv-details-body"),
    btnQuickRefresh: document.getElementById("btn-rv-quick-refresh"),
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

  function formatPoints(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return new Intl.NumberFormat("de-DE", {
      minimumFractionDigits: 4,
      maximumFractionDigits: 4,
    }).format(Number(val));
  }

  async function loadOverview() {
    try {
      const data = await shell().apiJson("/api/versicherungen/rentenversicherung-bfa");
      rvState.overview = data;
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
      values.projected_pension_eur !== null && values.projected_pension_eur !== undefined
        ? `${formatCompactEur(values.projected_pension_eur)}/M`
        : `${data.snapshot_count || 0}`;
  }

  function renderOverview() {
    const data = rvState.overview;
    if (!data) return;
    const { escapeHtml, formatMoney } = shell();
    const latest = data.latest || null;
    const contract = (latest && latest.contract) || {};
    const fields = contract.fields || {};
    const values = (latest && latest.values) || {};
    const statements = (latest && latest.renteninformationen) || [];

    const insNo = contract.insurance_number || "–";
    if (els.title) {
      els.title.textContent =
        insNo !== "–" ? `Rentenversicherung (BfA) · ${insNo}` : "Rentenversicherung (BfA) · Übersicht";
    }
    if (els.subtitle) {
      const insurer = contract.insurer || "Deutsche Rentenversicherung Bayern Süd";
      const asOf = values.as_of_date ? ` · Daten bis ${values.as_of_date}` : "";
      const stmt = values.statement_date ? ` (Info vom ${values.statement_date})` : "";
      els.subtitle.textContent = `${insurer}${asOf}${stmt}`;
    }

    if (!latest) {
      els.kpis.innerHTML = `<div class="empty-state">Noch keine Renteninformation gespeichert.</div>`;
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

    const retireDate = values.regular_retirement_date || fields["Beginn der Regelaltersrente"] || "01.06.2030";
    const rentenwert =
      values.current_pension_value_eur !== null && values.current_pension_value_eur !== undefined
        ? formatMoney(values.current_pension_value_eur, "EUR")
        : "–";
    const proj1 =
      values.projected_pension_1pct_eur !== null && values.projected_pension_1pct_eur !== undefined
        ? formatCompactEur(values.projected_pension_1pct_eur)
        : "–";
    const proj2 =
      values.projected_pension_2pct_eur !== null && values.projected_pension_2pct_eur !== undefined
        ? formatCompactEur(values.projected_pension_2pct_eur)
        : "–";

    els.kpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Künftige Regelaltersrente</span>
        <strong class="kpi-value amount-pos">${escapeHtml(formatMoney(values.projected_pension_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">mtl. ab ${escapeHtml(retireDate)} · ohne Anpassung</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Bisher erreichte Rente</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.current_pension_entitlement_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">mtl. · ${escapeHtml(formatPoints(values.earnings_points))} EP × ${escapeHtml(rentenwert)}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Volle Erwerbsminderung</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.full_disability_pension_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">mtl. bei heutigem Eintritt</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Anpassung 1 % / 2 % p.a.</span>
        <strong class="kpi-value">${escapeHtml(proj1)} / ${escapeHtml(proj2)}</strong>
        <span class="kpi-sub">mtl. Hochrechnung ohne Kaufkraftverlust</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Eingezahlte Beiträge</span>
        <strong class="kpi-value">${escapeHtml(formatMoney(values.contributions_total_eur ?? 0, "EUR"))}</strong>
        <span class="kpi-sub">AN + AG + öffentliche Kassen</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Entgeltpunkte (gesamt)</span>
        <strong class="kpi-value">${escapeHtml(formatPoints(values.earnings_points))} EP</strong>
        <span class="kpi-sub">Daten ${escapeHtml(values.data_period_from || "–")}–${escapeHtml(values.as_of_date || "–")}</span>
      </div>
    `;

    // Renteninformationen-Historie (neueste zuerst)
    if (statements.length) {
      const sorted = [...statements].sort((a, b) => Number(b.year || 0) - Number(a.year || 0));
      const rows = sorted
        .map((s) => {
          const noteHtml = s.notes
            ? `<div class="acc-name-sub" style="margin-top:2px;">${escapeHtml(s.notes)}</div>`
            : "";
          const pdfLinkHtml = s.pdf_filename
            ? ` <a href="/api/versicherungen/rentenversicherung-bfa/file/${encodeURIComponent(s.pdf_filename)}" target="_blank" rel="noopener" class="account-link-btn" style="margin-left:6px;">PDF ↗</a>`
            : "";
          const adjTxt =
            s.projected_pension_1pct_eur || s.projected_pension_2pct_eur
              ? `1 %: ${formatCompactEur(s.projected_pension_1pct_eur)} · 2 %: ${formatCompactEur(s.projected_pension_2pct_eur)}`
              : "–";
          return `
            <tr>
              <td>
                <strong>${escapeHtml(s.statement_date || String(s.year || "–"))}</strong>${pdfLinkHtml}
                <div class="acc-name-sub">Daten bis ${escapeHtml(s.as_of_date || "–")}</div>
                ${noteHtml}
              </td>
              <td class="col-right"><strong>${escapeHtml(formatMoney(s.projected_pension_eur, "EUR"))}</strong><div class="acc-name-sub">${escapeHtml(adjTxt)}</div></td>
              <td class="col-right">${escapeHtml(formatMoney(s.current_pension_entitlement_eur, "EUR"))}</td>
              <td class="col-right">${escapeHtml(formatMoney(s.full_disability_pension_eur, "EUR"))}</td>
              <td class="col-right">${escapeHtml(formatPoints(s.earnings_points))}<div class="acc-name-sub">${escapeHtml(formatMoney(s.current_pension_value_eur, "EUR"))}/EP</div></td>
              <td class="col-right">${escapeHtml(formatMoney(s.contributions_total_eur, "EUR"))}</td>
            </tr>
          `;
        })
        .join("");

      const rangeTxt =
        sorted.length > 1
          ? `${sorted[sorted.length - 1].year}–${sorted[0].year}`
          : String(sorted[0].year || "");

      els.history.innerHTML = `
        <div class="card card-table">
          <div class="card-header-inline">
            <span class="card-title">Renteninformationen (${escapeHtml(rangeTxt)})</span>
            <span class="subtitle">${sorted.length} ${sorted.length === 1 ? "Beleg" : "Belege"} · neueste zuerst</span>
          </div>
          <div class="accounts-table-inline">
            <table class="accounts-table">
              <thead>
                <tr>
                  <th>Renteninformation</th>
                  <th class="col-right">Regelaltersrente (mtl.)</th>
                  <th class="col-right">Bisher erreicht</th>
                  <th class="col-right">Erwerbsminderung</th>
                  <th class="col-right">Entgeltpunkte</th>
                  <th class="col-right">Beiträge gesamt</th>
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
          <div class="detail-amount amount-pos">${escapeHtml(formatMoney(values.projected_pension_eur ?? 0, "EUR"))} / Monat</div>
          <div class="detail-counterparty-title">${escapeHtml(contract.insurer || "Deutsche Rentenversicherung Bayern Süd")} · ${escapeHtml(insNo)}</div>
          <div class="subtitle">Künftige Regelaltersrente ab ${escapeHtml(retireDate)} · Renteninformation vom ${escapeHtml(values.statement_date || "–")}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Stammdaten &amp; Rentenkonto</h3>
        ${kv("Versicherungsnummer", fields["Versicherungsnummer"] || insNo)}
        ${kv("Rentenversicherungsträger", fields["Rentenversicherungsträger"] || contract.insurer)}
        ${kv("Versicherte Person", fields["Versicherte Person"])}
        ${kv("Berücksichtigter Zeitraum", fields["Berücksichtigter Zeitraum"])}
        ${kv("Beginn der Regelaltersrente", fields["Beginn der Regelaltersrente"] || retireDate)}
        ${kv("Aktueller Rentenwert", fields["Aktueller Rentenwert"])}
        ${kv("Durchschnittsverdienst", fields["Durchschnittsverdienst (alle Versicherten)"])}
      </div>

      <div class="detail-section">
        <h3>Rentenansprüche (monatlich, brutto)</h3>
        ${kv("Bisher erreichte Rentenanwartschaft", formatMoney(values.current_pension_entitlement_eur, "EUR"))}
        ${kv("Künftige Regelaltersrente (ohne Anpassung)", formatMoney(values.projected_pension_eur, "EUR"))}
        ${kv("Mit 1 % jährlicher Rentenanpassung", `ca. ${formatCompactEur(values.projected_pension_1pct_eur)}`)}
        ${kv("Mit 2 % jährlicher Rentenanpassung", `ca. ${formatCompactEur(values.projected_pension_2pct_eur)}`)}
        ${kv("Rente wegen voller Erwerbsminderung", formatMoney(values.full_disability_pension_eur, "EUR"))}
        ${kv("Erworbene Entgeltpunkte", `${formatPoints(values.earnings_points)} EP`)}
      </div>

      <div class="detail-section">
        <h3>Bisher erhaltene Rentenbeiträge (bis ${escapeHtml(values.as_of_date || "–")})</h3>
        ${kv("Von Ihnen (Arbeitnehmer)", formatMoney(values.contributions_employee_eur, "EUR"))}
        ${kv("Von Ihrem/n Arbeitgeber/n", formatMoney(values.contributions_employer_eur, "EUR"))}
        ${kv("Von öffentlichen Kassen", formatMoney(values.contributions_public_eur, "EUR"))}
        ${kv("Summe Rentenbeiträge", formatMoney(values.contributions_total_eur, "EUR"))}
      </div>

      <div class="detail-section">
        <h3>Hinweise &amp; Abgaben</h3>
        ${kv("Erwerbsminderungsrente", fields["Erwerbsminderungsrente (Zurechnungszeit)"])}
        ${kv("Steuern &amp; KV/PV", fields["Steuer- & Abgabenhinweis"])}
        ${kv("Kaufkraftverlust", fields["Kaufkraftverlust-Hinweis"])}
      </div>

      <div class="detail-section">
        <h3>Kontakt &amp; Service</h3>
        ${kv("Standort Landshut", fields["Adresse Landshut"])}
        ${kv("Standort München", fields["Adresse München"])}
        ${kv("Servicetelefon", fields["Servicetelefon"])}
        ${kv("E-Mail &amp; Online-Dienste", fields["E-Mail & Online-Dienste"])}
      </div>

      <div class="detail-section">
        <h3>Lokale Dokumente &amp; Snapshots</h3>
        ${kv("Dokument-Ordner", data.source_root || "–")}
        ${kv("Dateien im Ordner", String(data.local_document_count ?? 0))}
        ${kv("Erfasste Renteninformationen", String(statements.length))}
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

  window.HomeOfficeRentenversicherungBfa = {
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

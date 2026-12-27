/* Home-Office Dienstleister (EVF & SWM – Überblick, Update & Dokumente) */

(() => {
  "use strict";

  const CATEGORY_LABELS = {
    strom: "Strom",
    internet: "Internet / VDSL",
    mobilfunk: "Mobilfunk",
    heizung: "Heizung",
    netzanschluss: "Netzanschluss",
    sonstiges: "Sonstiges",
  };

  const DOC_TYPE_LABELS = {
    vertrag: "Vertrag",
    jahresrechnung: "Jahresrechnung",
    monatsrechnung: "Monatsrechnung",
    preisanpassung: "Preisanpassung",
    zaehlerstand: "Zählerstand",
    anschluss: "Anschluss",
    info: "Info / Beilage",
  };

  const dlState = {
    providers: null,
    selectedProviderId: "evf",
    activeProvider: "evf",
    overviews: {},
    docsResps: {},
    selectedDocId: null,
    lastRescan: {},
    filterTimer: null,
  };

  const els = {
    // Nav badges
    navProvidersCount: document.getElementById("nav-dienstleister-count"),
    navEvfBadge: document.getElementById("nav-dl-evf-badge"),
    navEvfDocsCount: document.getElementById("nav-dl-evf-docs-count"),
    navSwmBadge: document.getElementById("nav-dl-swm-badge"),
    navSwmDocsCount: document.getElementById("nav-dl-swm-docs-count"),
    navTelekomBadge: document.getElementById("nav-dl-telekom-badge"),
    navTelekomDocsCount: document.getElementById("nav-dl-telekom-docs-count"),
    navHandyvertragBadge: document.getElementById("nav-dl-handyvertrag-badge"),
    navHandyvertragDocsCount: document.getElementById("nav-dl-handyvertrag-docs-count"),

    // Dienstleister overview
    providersList: document.getElementById("dl-providers-list"),
    providersDetails: document.getElementById("dl-providers-details-body"),
    sumProviders: document.getElementById("dl-sum-providers"),
    sumDocs: document.getElementById("dl-sum-docs"),
    sumMonthly: document.getElementById("dl-sum-monthly"),
    btnProvidersRefresh: document.getElementById("btn-dl-providers-refresh"),

    // Provider Overview (shared EVF / SWM)
    evfTitle: document.getElementById("evf-overview-title"),
    evfSubtitle: document.getElementById("evf-overview-subtitle"),
    evfKpis: document.getElementById("evf-overview-kpis"),
    evfContracts: document.getElementById("evf-contracts-wrap"),
    evfReadings: document.getElementById("evf-readings-wrap"),
    evfDetails: document.getElementById("evf-details-body"),
    btnEvfGoDocs: document.getElementById("btn-evf-go-docs"),
    btnEvfGoUpdate: document.getElementById("btn-evf-go-update"),
    btnEvfRefresh: document.getElementById("btn-evf-refresh"),

    // Provider Update
    evfUpdateTitle: document.getElementById("evf-update-title"),
    evfUpdateSubtitle: document.getElementById("evf-update-subtitle"),
    evfUpdateBody: document.getElementById("evf-update-body"),
    evfUpdateDetails: document.getElementById("evf-update-details-body"),
    btnEvfUpdateBack: document.getElementById("btn-evf-update-back"),
    btnEvfUpdateRescan: document.getElementById("btn-evf-update-rescan"),

    // Provider Documents
    evfDocsTitle: document.getElementById("evf-docs-title"),
    evfDocsSubtitle: document.getElementById("evf-docs-subtitle"),
    evfDocsList: document.getElementById("evf-docs-list"),
    evfDocDetailTitle: document.getElementById("evf-doc-detail-title"),
    evfDocDetails: document.getElementById("evf-doc-details-body"),
    evfDocsSumShown: document.getElementById("evf-docs-sum-shown"),
    evfDocsSumImportant: document.getElementById("evf-docs-sum-important"),
    evfDocsSumTotal: document.getElementById("evf-docs-sum-total"),
    filterQuery: document.getElementById("evf-docs-filter-query"),
    filterCategory: document.getElementById("evf-docs-filter-category"),
    filterImportant: document.getElementById("evf-docs-filter-important"),
    btnFilterReset: document.getElementById("btn-evf-docs-filter-reset"),
    btnEvfDocsBack: document.getElementById("btn-evf-docs-back"),
    btnEvfDocsRescan: document.getElementById("btn-evf-docs-rescan"),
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

  function formatNumber(val, decimals = 1) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return new Intl.NumberFormat("de-DE", {
      minimumFractionDigits: decimals,
      maximumFractionDigits: decimals,
    }).format(Number(val));
  }

  function getProviderNavEls(providerId) {
    if (providerId === "swm") return { badgeEl: els.navSwmBadge, docsEl: els.navSwmDocsCount };
    if (providerId === "telekom") return { badgeEl: els.navTelekomBadge, docsEl: els.navTelekomDocsCount };
    if (providerId === "handyvertrag") return { badgeEl: els.navHandyvertragBadge, docsEl: els.navHandyvertragDocsCount };
    return { badgeEl: els.navEvfBadge, docsEl: els.navEvfDocsCount };
  }

  function setProviderBadge(providerId, data) {
    if (!data) return;
    const { badgeEl, docsEl } = getProviderNavEls(providerId);
    if (badgeEl) {
      const m = Number(data.monthly_total_eur ?? 0);
      badgeEl.textContent = m > 0 ? `${Math.round(m)} €/M` : `${data.contract_count ?? 1}`;
    }
    if (docsEl) {
      const imp = data.important_documents ?? data.important_count ?? 0;
      const tot = data.total_documents ?? data.total_count ?? 0;
      docsEl.textContent = `${imp}/${tot}`;
    }
  }

  function updateAllNavBadges(providersData) {
    if (!providersData) return;
    if (els.navProvidersCount) {
      els.navProvidersCount.textContent = String(providersData.count ?? (providersData.providers || []).length);
    }
    for (const p of providersData.providers || []) {
      setProviderBadge(p.id, p);
    }
  }

  // ---------- API Loaders ----------

  async function loadProviders() {
    try {
      const data = await shell().apiJson("/api/dienstleister");
      dlState.providers = data;
      updateAllNavBadges(data);
      return data;
    } catch {
      return null;
    }
  }

  async function loadProviderOverview(providerId = dlState.activeProvider) {
    try {
      const data = await shell().apiJson(`/api/dienstleister/${encodeURIComponent(providerId)}`);
      dlState.overviews[providerId] = data;
      setProviderBadge(providerId, data);
      return data;
    } catch {
      return null;
    }
  }

  async function loadProviderDocs(providerId = dlState.activeProvider) {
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
    try {
      const data = await shell().apiJson(
        `/api/dienstleister/${encodeURIComponent(providerId)}/documents${qs ? `?${qs}` : ""}`
      );
      dlState.docsResps[providerId] = data;
      const { docsEl } = getProviderNavEls(providerId);
      if (docsEl) {
        docsEl.textContent = `${data.important_count ?? 0}/${data.total_count ?? 0}`;
      }
      return data;
    } catch {
      return null;
    }
  }

  // ---------- Render: Dienstleister Overview ----------

  function renderProviderSummaryDetail(p) {
    if (!els.providersDetails || !p) return;
    const { escapeHtml } = shell();
    els.providersDetails.innerHTML = `
      <div class="detail-section">
        <h3>Aktiver Dienstleister: ${escapeHtml(p.name)}</h3>
        <div class="detail-kv"><span class="k">Name</span><span class="v">${escapeHtml(p.full_name || "")}</span></div>
        <div class="detail-kv"><span class="k">Lieferanschrift</span><span class="v">${escapeHtml(p.delivery_address || "–")}</span></div>
        <div class="detail-kv"><span class="k">Verträge</span><span class="v">${escapeHtml(String(p.contract_count ?? 0))} aktiv</span></div>
        <div class="detail-kv"><span class="k">Dokumentenordner</span><span class="v"><code>${escapeHtml(p.source_root || "–")}</code></span></div>
        <div class="detail-kv"><span class="k">Stand</span><span class="v">${escapeHtml(p.as_of_date || "–")}</span></div>
      </div>
      <div class="detail-section">
        <h3>Schnellzugriff</h3>
        <div class="btn-row-compact" style="margin-top:6px;">
          <button type="button" class="btn btn-primary btn-sm" id="btn-dl-det-open-overview">${escapeHtml(p.name)} Überblick öffnen</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-dl-det-open-docs">Dokumente</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-dl-det-open-update">Update</button>
        </div>
      </div>
    `;
    document.getElementById("btn-dl-det-open-overview")?.addEventListener("click", () => shell().switchView(`dl-${p.id}`));
    document
      .getElementById("btn-dl-det-open-docs")
      ?.addEventListener("click", () => shell().switchView(`dl-${p.id}-dokumente`));
    document
      .getElementById("btn-dl-det-open-update")
      ?.addEventListener("click", () => shell().switchView(`dl-${p.id}-update`));
  }

  function renderProviders() {
    const data = dlState.providers;
    if (!data || !els.providersList) return;
    const { escapeHtml, formatMoney } = shell();
    const providers = data.providers || [];

    if (els.sumProviders) els.sumProviders.textContent = String(providers.length);
    if (els.sumDocs) els.sumDocs.textContent = `${data.important_documents ?? 0} / ${data.total_documents ?? 0}`;
    if (els.sumMonthly) els.sumMonthly.textContent = formatMoney(data.monthly_total_eur ?? 0, "EUR");

    if (!providers.length) {
      els.providersList.innerHTML = `<div class="empty-state">Noch keine Dienstleister eingerichtet.</div>`;
      return;
    }

    if (!providers.some((p) => p.id === dlState.selectedProviderId)) {
      dlState.selectedProviderId = providers[0].id;
    }

    const rows = providers
      .map((p) => {
        const selected = p.id === dlState.selectedProviderId ? "selected" : "";
        return `
      <tr class="clickable-row ${selected}" data-dl-row="${escapeHtml(p.id)}">
        <td>
          <strong>${escapeHtml(p.name)}</strong>
          <div class="acc-name-sub">${escapeHtml(p.full_name || "")}</div>
        </td>
        <td>${escapeHtml((p.service_types || []).join(" · "))}</td>
        <td><span class="pill pill-ok">${escapeHtml(p.status_label || "Aktiv")}</span></td>
        <td class="col-right"><strong>${escapeHtml(formatMoney(p.monthly_total_eur ?? 0, "EUR"))}</strong>/M</td>
        <td class="col-right">
          ${escapeHtml(String(p.important_documents ?? 0))} / ${escapeHtml(String(p.total_documents ?? 0))}
          <div style="margin-top:3px;"><a href="#dl-${escapeHtml(p.id)}" class="account-link-btn" data-dl-open="${escapeHtml(p.id)}">Öffnen →</a></div>
        </td>
      </tr>`;
      })
      .join("");

    els.providersList.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>Dienstleister</th>
            <th>Bereiche</th>
            <th>Status</th>
            <th class="col-right">Kosten / Monat</th>
            <th class="col-right">Dokumente (wichtig/ges.)</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    `;

    els.providersList.querySelectorAll("[data-dl-row]").forEach((row) => {
      row.addEventListener("click", () => {
        const id = row.getAttribute("data-dl-row");
        dlState.selectedProviderId = id;
        els.providersList.querySelectorAll("[data-dl-row]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-dl-row") === id);
        });
        const p = providers.find((x) => x.id === id);
        if (p) renderProviderSummaryDetail(p);
      });
      row.addEventListener("dblclick", () => {
        const id = row.getAttribute("data-dl-row");
        if (id) shell().switchView(`dl-${id}`);
      });
    });

    els.providersList.querySelectorAll("[data-dl-open]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const id = link.getAttribute("data-dl-open");
        if (id) shell().switchView(`dl-${id}`);
      });
    });

    const active = providers.find((p) => p.id === dlState.selectedProviderId) || providers[0];
    if (active) renderProviderSummaryDetail(active);
  }

  // ---------- Render: Provider Overview (EVF / SWM) ----------

  function renderProviderOverview() {
    const pid = dlState.activeProvider;
    const data = dlState.overviews[pid];
    if (!data) return;
    const { escapeHtml, formatMoney } = shell();
    const contracts = data.contracts || [];
    const strom = contracts.find((c) => c.category === "strom") || null;
    const internet = contracts.find((c) => c.category === "internet" || c.category === "mobilfunk") || null;
    const pricing = strom?.pricing || {};
    const stromBill = strom?.latest_bill || {};
    const interim = strom?.interim_info || null;

    if (els.evfTitle) {
      els.evfTitle.textContent = `${data.name || pid.toUpperCase()} · Überblick (${data.delivery_address || "–"})`;
    }
    if (els.evfSubtitle) {
      const asOf = data.as_of_date ? ` · Stand ${data.as_of_date}` : "";
      els.evfSubtitle.textContent = `${data.full_name || data.name}${asOf}`;
    }

    if (els.evfKpis) {
      const cards = [];
      if (strom && internet) {
        const inetBill = internet.latest_bill || {};
        cards.push(`
          <div class="kpi-card">
            <span class="kpi-label">Laufende Kosten / Monat</span>
            <strong class="kpi-value">${escapeHtml(formatMoney(data.monthly_total_eur ?? 0, "EUR"))}</strong>
            <span class="kpi-sub">Strom ${escapeHtml(formatMoney(strom.monthly_cost_eur ?? 0, "EUR"))} + Internet ${escapeHtml(formatMoney(internet.monthly_cost_eur ?? 0, "EUR"))}</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Strom-Arbeitspreis (${escapeHtml(pricing.effective_from || "aktuell")})</span>
            <strong class="kpi-value">${escapeHtml(formatNumber(pricing.work_price_ct_kwh_gross, 2))} ct/kWh</strong>
            <span class="kpi-sub">brutto · GP ${escapeHtml(formatMoney(pricing.base_price_eur_year_gross ?? 0, "EUR"))}/J</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Strom-Jahresverbrauch</span>
            <strong class="kpi-value">${escapeHtml(String(stromBill.consumption_kwh ?? "–"))} kWh</strong>
            <span class="kpi-sub">${escapeHtml(formatMoney(stromBill.total_eur ?? 0, "EUR"))} (Vorjahr: ${escapeHtml(String(stromBill.prev_consumption_kwh ?? "–"))} kWh)</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">${escapeHtml(internet.name || "Internet")}</span>
            <strong class="kpi-value">${escapeHtml(formatMoney(internet.monthly_cost_eur ?? 0, "EUR"))}/M</strong>
            <span class="kpi-sub">Letzte Rechnung: ${escapeHtml(inetBill.bill_date || "–")} · Ende ${escapeHtml(internet.contract_end || "–")}</span>
          </div>
        `);
      } else if (internet) {
        const inetBill = internet.latest_bill || {};
        cards.push(`
          <div class="kpi-card">
            <span class="kpi-label">Monatliche Gesamtkosten</span>
            <strong class="kpi-value">${escapeHtml(formatMoney(data.monthly_total_eur ?? 0, "EUR"))}</strong>
            <span class="kpi-sub">${escapeHtml(internet.monthly_cost_label || "Monatsbetrag brutto")}</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Tarif-Grundpreis</span>
            <strong class="kpi-value">${escapeHtml(formatMoney(internet.base_price_eur_month ?? internet.monthly_cost_eur ?? 0, "EUR"))}/M</strong>
            <span class="kpi-sub">${escapeHtml(internet.name || "Festnetz")}</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Bindung / Kündigung</span>
            <strong class="kpi-value">${escapeHtml(internet.contract_end || "Unbefristet")}</strong>
            <span class="kpi-sub">${internet.latest_cancellation_date ? `Spätester Eingang: ${escapeHtml(internet.latest_cancellation_date)}` : escapeHtml(internet.notice_period || "–")}</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Letzte Rechnung</span>
            <strong class="kpi-value">${escapeHtml(formatMoney(inetBill.total_eur ?? 0, "EUR"))}</strong>
            <span class="kpi-sub">${escapeHtml(inetBill.bill_date || "–")} · ${escapeHtml(inetBill.period || "")}</span>
          </div>
        `);
      } else if (strom) {
        cards.push(`
          <div class="kpi-card">
            <span class="kpi-label">Aktueller Abschlag / Monat</span>
            <strong class="kpi-value">${escapeHtml(formatMoney(data.monthly_total_eur ?? 0, "EUR"))}</strong>
            <span class="kpi-sub">${escapeHtml(strom.monthly_cost_label || "Monatlicher Abschlag")}</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Arbeitspreis (ab ${escapeHtml(pricing.effective_from || "aktuell")})</span>
            <strong class="kpi-value">${escapeHtml(formatNumber(pricing.work_price_ct_kwh_gross, 2))} ct/kWh</strong>
            <span class="kpi-sub">brutto (${escapeHtml(formatNumber(pricing.work_price_ct_kwh_net, 2))} ct netto) · GP ${escapeHtml(formatMoney(pricing.base_price_eur_year_gross ?? 0, "EUR"))}/J</span>
          </div>
          <div class="kpi-card">
            <span class="kpi-label">Letzte Jahresrechnung</span>
            <strong class="kpi-value">${escapeHtml(String(stromBill.consumption_kwh ?? "–"))} kWh</strong>
            <span class="kpi-sub">${escapeHtml(formatMoney(stromBill.total_eur ?? 0, "EUR"))} (Vorjahr: ${escapeHtml(String(stromBill.prev_consumption_kwh ?? "–"))} kWh)</span>
          </div>
        `);
        if (interim) {
          cards.push(`
            <div class="kpi-card">
              <span class="kpi-label">Zwischenstand § 40b (${escapeHtml(interim.date || "–")})</span>
              <strong class="kpi-value amount-pos">+${escapeHtml(formatMoney(interim.projected_credit_eur ?? 0, "EUR"))}</strong>
              <span class="kpi-sub">${escapeHtml(formatMoney(interim.estimated_cost_eur ?? 0, "EUR"))} geschätzt vs. ${escapeHtml(formatMoney(interim.paid_advances_eur ?? 0, "EUR"))} bezahlt</span>
            </div>
          `);
        }
      }

      cards.push(`
        <div class="kpi-card">
          <span class="kpi-label">Dokumente (Wichtig / Gesamt)</span>
          <strong class="kpi-value">${escapeHtml(String(data.important_documents ?? 0))} / ${escapeHtml(String(data.total_documents ?? 0))}</strong>
          <span class="kpi-sub">${data.source_exists ? "Ordner erreichbar (Read-Only)" : "Ordner nicht gefunden"}</span>
        </div>
      `);
      els.evfKpis.innerHTML = cards.join("");
    }

    if (els.evfContracts) {
      const rows = contracts
        .map((c) => {
          const bill = c.latest_bill || {};
          const pdfBtn = bill.pdf_filename
            ? ` <a href="/api/dienstleister/${encodeURIComponent(pid)}/file/${encodeURIComponent(bill.pdf_filename)}" target="_blank" rel="noopener" class="account-link-btn" style="margin-left:6px;">PDF ↗</a>`
            : "";
          return `
            <tr>
              <td>
                <strong>${escapeHtml(c.name || "–")}</strong>
                <div class="acc-name-sub">Vertragskonto ${escapeHtml(c.customer_number || "–")} · SEPA ${escapeHtml(c.sepa_mandate || "–")}</div>
              </td>
              <td><span class="pill pill-ok">${escapeHtml(c.status || "Aktiv")}</span></td>
              <td>
                ${c.start_date ? `Seit ${escapeHtml(c.start_date)}` : "Unbefristet"}
                <div class="acc-name-sub">${escapeHtml(c.notice_period || "")}</div>
              </td>
              <td class="col-right">
                <strong>${escapeHtml(formatMoney(c.monthly_cost_eur ?? 0, "EUR"))}</strong>
                <div class="acc-name-sub">${escapeHtml(c.monthly_cost_label || "")}</div>
              </td>
              <td>
                ${escapeHtml(bill.bill_date || "–")}${pdfBtn}
                <div class="acc-name-sub">${escapeHtml(bill.period || "")}${bill.total_eur != null ? ` · ${escapeHtml(formatMoney(bill.total_eur, "EUR"))}` : ""}</div>
              </td>
            </tr>`;
        })
        .join("");

      els.evfContracts.innerHTML = `
        <div class="overview-section" style="margin-top:16px;">
          <div class="overview-section-head">
            <h3>Aktive Verträge</h3>
            <span class="subtitle">${contracts.length} Vertrag / Verträge</span>
          </div>
          <table class="data-table">
            <thead>
              <tr>
                <th>Vertrag / Konto</th>
                <th>Status</th>
                <th>Laufzeit / Frist</th>
                <th class="col-right">Monatlich</th>
                <th>Letzte Abrechnung</th>
              </tr>
            </thead>
            <tbody>${rows}</tbody>
          </table>
        </div>
      `;
    }

    if (els.evfReadings) {
      const readings = strom?.meter_readings || [];
      const meter = strom?.meter || {};
      if (readings.length) {
        const rRows = readings
          .map(
            (r) => `
          <tr>
            <td><strong>${escapeHtml(r.date || "–")}</strong></td>
            <td class="col-right"><strong>${escapeHtml(formatNumber(r.value_kwh, 1))} kWh</strong></td>
            <td>${escapeHtml(r.source || "–")}</td>
          </tr>`
          )
          .join("");
        els.evfReadings.innerHTML = `
          <div class="overview-section" style="margin-top:16px;">
            <div class="overview-section-head">
              <h3>Zählerstände (Stromzähler ${escapeHtml(meter.meter_number || "–")})</h3>
              <span class="subtitle">MaLo ${escapeHtml(meter.malo_id || "–")}</span>
            </div>
            <table class="data-table">
              <thead>
                <tr>
                  <th>Datum</th>
                  <th class="col-right">Zählerstand</th>
                  <th>Quelle</th>
                </tr>
              </thead>
              <tbody>${rRows}</tbody>
            </table>
          </div>
        `;
      } else {
        els.evfReadings.innerHTML = "";
      }
    }

    if (els.evfDetails) {
      const contact = data.contact || {};
      const portal = data.portal || {};
      const meter = strom?.meter || null;
      els.evfDetails.innerHTML = `
        <div class="detail-section">
          <h3>Stammdaten &amp; Verbrauchsstelle</h3>
          <div class="detail-kv"><span class="k">Anbieter</span><span class="v">${escapeHtml(data.full_name || data.name)}</span></div>
          <div class="detail-kv"><span class="k">Lieferanschrift</span><span class="v"><strong>${escapeHtml(data.delivery_address || "–")}</strong></span></div>
          <div class="detail-kv"><span class="k">Rechnungsanschrift</span><span class="v">${escapeHtml(data.billing_address || "–")}</span></div>
          ${
            meter
              ? `<div class="detail-kv"><span class="k">Zählernummer</span><span class="v"><code>${escapeHtml(meter.meter_number || "–")}</code> (${escapeHtml(meter.tariff_type || "–")})</span></div>
                 <div class="detail-kv"><span class="k">Marktlokation (MaLo)</span><span class="v"><code>${escapeHtml(meter.malo_id || "–")}</code></span></div>
                 <div class="detail-kv"><span class="k">Messlokation (MeLo)</span><span class="v"><code style="font-size:11px;">${escapeHtml(meter.melo_id || "–")}</code></span></div>`
              : ""
          }
          ${
            internet?.contract_number
              ? `<div class="detail-kv"><span class="k">Vertragsnummer</span><span class="v"><code>${escapeHtml(internet.contract_number)}</code></span></div>`
              : ""
          }
          ${
            internet?.phone_number
              ? `<div class="detail-kv"><span class="k">Hauptrufnummer</span><span class="v"><code>${escapeHtml(internet.phone_number)}</code></span></div>`
              : ""
          }
        </div>
        <div class="detail-section">
          <h3>Kontakt &amp; Kundenportal</h3>
          ${contact.address ? `<div class="detail-kv"><span class="k">Anschrift</span><span class="v">${escapeHtml(contact.address)}</span></div>` : ""}
          ${contact.strom_phone ? `<div class="detail-kv"><span class="k">Telefon</span><span class="v">${escapeHtml(contact.strom_phone)}</span></div>` : ""}
          ${contact.strom_email ? `<div class="detail-kv"><span class="k">E-Mail</span><span class="v">${escapeHtml(contact.strom_email)}</span></div>` : ""}
          ${contact.internet_phone ? `<div class="detail-kv"><span class="k">Internet-Hotline</span><span class="v">${escapeHtml(contact.internet_phone)} (${escapeHtml(contact.internet_email || "")})</span></div>` : ""}
          ${portal.url ? `<div class="detail-kv"><span class="k">Kundenportal</span><span class="v"><a href="${escapeHtml(portal.url)}" target="_blank" rel="noopener">${escapeHtml(portal.url)} ↗</a></span></div>` : ""}
          <div class="detail-kv"><span class="k">Dokumentenordner</span><span class="v"><code style="font-size:11px;">${escapeHtml(data.source_root || "–")}</code></span></div>
        </div>
      `;
    }
  }

  // ---------- Render: Provider Update ----------

  function renderProviderUpdate() {
    const pid = dlState.activeProvider;
    const data = dlState.overviews[pid];
    const { escapeHtml } = shell();
    const label = data?.name || pid.toUpperCase();
    const planned = data?.planned_updates || [];

    if (els.evfUpdateTitle) els.evfUpdateTitle.textContent = `${label} · Update`;
    if (els.evfUpdateSubtitle) {
      els.evfUpdateSubtitle.textContent = `Funktionen zum Aktualisieren der ${label}-Daten (geplant)`;
    }

    if (els.evfUpdateBody) {
      const cards = planned
        .map(
          (item) => `
        <div class="placeholder-card" style="margin-bottom:12px;">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;">
            <h3 style="margin:0;">${escapeHtml(item.title)}</h3>
            <span class="pill pill-muted">${escapeHtml(item.status || "Später")}</span>
          </div>
          <p style="margin-top:8px;">${escapeHtml(item.description || "")}</p>
        </div>`
        )
        .join("");

      els.evfUpdateBody.innerHTML =
        cards || `<div class="placeholder-card"><h3>Update folgt später</h3><p>Für ${escapeHtml(label)} sind noch keine automatischen Update-Schritte hinterlegt.</p></div>`;
    }

    if (els.evfUpdateDetails) {
      const scan = dlState.lastRescan[pid];
      const scanHtml = scan
        ? `
          <div class="detail-kv"><span class="k">Gescannte Dateien</span><span class="v">${escapeHtml(String(scan.scanned_files))}</span></div>
          <div class="detail-kv"><span class="k">Neu aufgenommen</span><span class="v">${escapeHtml(String(scan.inserted))}</span></div>
          <div class="detail-kv"><span class="k">Aktualisiert</span><span class="v">${escapeHtml(String(scan.updated))}</span></div>
          <div class="detail-kv"><span class="k">Wichtig / Gesamt</span><span class="v">${escapeHtml(String(scan.important_count))} / ${escapeHtml(String(scan.total_count))}</span></div>
        `
        : `<p class="subtitle">Klicke auf „📂 Ordner jetzt scannen“, um neue Dateien aus <code>${escapeHtml(data?.source_root || "–")}</code> read-only zu erfassen.</p>`;

      els.evfUpdateDetails.innerHTML = `
        <div class="detail-section">
          <h3>Dokumentenordner-Scan (Read-Only)</h3>
          ${scanHtml}
        </div>
        <div class="detail-section">
          <h3>Schreibschutz</h3>
          <p class="subtitle">Originaldateien unter <code>${escapeHtml(data?.source_root || "–")}</code> werden niemals verändert, umbenannt oder gelöscht.</p>
        </div>
      `;
    }
  }

  // ---------- Render: Provider Documents ----------

  function renderProviderDocs() {
    const pid = dlState.activeProvider;
    const resp = dlState.docsResps[pid];
    const ov = dlState.overviews[pid];
    const label = ov?.name || pid.toUpperCase();
    if (!resp || !els.evfDocsList) return;
    const { escapeHtml, formatMoney } = shell();
    const docs = resp.documents || [];

    if (els.evfDocsTitle) els.evfDocsTitle.textContent = `${label} · Dokumente`;
    if (els.evfDocsSubtitle) {
      els.evfDocsSubtitle.textContent = `${resp.source_root} · ${resp.important_count} wichtig / ${resp.total_count} gesamt (Read-Only)`;
    }
    if (els.evfDocsSumShown) els.evfDocsSumShown.textContent = String(resp.filtered_count ?? docs.length);
    if (els.evfDocsSumImportant) els.evfDocsSumImportant.textContent = String(resp.important_count ?? 0);
    if (els.evfDocsSumTotal) els.evfDocsSumTotal.textContent = String(resp.total_count ?? 0);

    if (!docs.length) {
      els.evfDocsList.innerHTML = `<div class="empty-state">Keine Dokumente für den aktuellen Filter. Deaktiviere „Nur wichtige“, um alle ${escapeHtml(String(resp.total_count ?? 0))} Dateien zu sehen.</div>`;
      if (els.evfDocDetails) {
        els.evfDocDetails.innerHTML = `<div class="empty-state">Kein Dokument ausgewählt.</div>`;
      }
      return;
    }

    if (!docs.some((d) => d.doc_id === dlState.selectedDocId)) {
      dlState.selectedDocId = docs[0].doc_id;
    }

    const rows = docs
      .map((doc) => {
        const selected = doc.doc_id === dlState.selectedDocId ? "selected" : "";
        const catLabel = CATEGORY_LABELS[doc.category] || doc.category || "Sonstiges";
        const typeLabel = DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type || "Dokument";
        const impPill = doc.important
          ? `<span class="pill pill-ok">★ Wichtig</span>`
          : `<span class="pill pill-muted">Archiv</span>`;
        const amtHtml =
          doc.amount_eur != null ? ` · <strong>${escapeHtml(formatMoney(doc.amount_eur, "EUR"))}</strong>` : "";
        return `
          <tr class="clickable-row ${selected}" data-dl-doc="${escapeHtml(doc.doc_id)}">
            <td>
              <strong>${escapeHtml(doc.title || doc.filename)}</strong>
              <div class="acc-name-sub">${escapeHtml(doc.doc_date || "ohne Datum")} · ${escapeHtml(catLabel)} · ${escapeHtml(typeLabel)}${amtHtml}</div>
            </td>
            <td class="col-right">
              ${impPill}
              <div class="acc-name-sub">${escapeHtml(formatSize(doc.file_size))}${doc.pages ? ` · ${doc.pages} S.` : ""}</div>
            </td>
          </tr>`;
      })
      .join("");

    els.evfDocsList.innerHTML = `
      <table class="data-table">
        <thead>
          <tr>
            <th>Dokument</th>
            <th class="col-right">Relevanz</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
    `;

    els.evfDocsList.querySelectorAll("[data-dl-doc]").forEach((row) => {
      row.addEventListener("click", () => {
        dlState.selectedDocId = row.getAttribute("data-dl-doc");
        els.evfDocsList.querySelectorAll("[data-dl-doc]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-dl-doc") === dlState.selectedDocId);
        });
        const found = docs.find((d) => d.doc_id === dlState.selectedDocId);
        if (found) renderDocDetail(found);
      });
    });

    const active = docs.find((d) => d.doc_id === dlState.selectedDocId) || docs[0];
    if (active) renderDocDetail(active);
  }

  function renderDocDetail(doc) {
    if (!els.evfDocDetails) return;
    const { escapeHtml, formatMoney } = shell();
    if (els.evfDocDetailTitle) els.evfDocDetailTitle.textContent = doc.title || doc.filename;

    const catLabel = CATEGORY_LABELS[doc.category] || doc.category || "Sonstiges";
    const typeLabel = DOC_TYPE_LABELS[doc.doc_type] || doc.doc_type || "Dokument";

    els.evfDocDetails.innerHTML = `
      <div class="detail-section">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px;">
          <button type="button" class="btn ${doc.important ? "btn-primary" : "btn-secondary"} btn-sm" id="btn-evf-doc-toggle-imp">
            ${doc.important ? "★ Als wichtig markiert" : "☆ Als wichtig markieren"}
          </button>
          ${doc.file_exists ? `<a href="${escapeHtml(doc.api_url)}" target="_blank" rel="noopener" class="btn btn-secondary btn-sm">Original öffnen ↗</a>` : ""}
        </div>
        <div class="detail-kv"><span class="k">Datum</span><span class="v">${escapeHtml(doc.doc_date || "–")}</span></div>
        <div class="detail-kv"><span class="k">Bereich / Typ</span><span class="v">${escapeHtml(catLabel)} · ${escapeHtml(typeLabel)}</span></div>
        <div class="detail-kv"><span class="k">Relevanz</span><span class="v">${doc.important ? "Wichtig" : "Sekundär / Historisch"}</span></div>
        ${doc.customer_number ? `<div class="detail-kv"><span class="k">Kunden-/Vertragskonto</span><span class="v"><code>${escapeHtml(doc.customer_number)}</code></span></div>` : ""}
        ${doc.reference ? `<div class="detail-kv"><span class="k">Referenz / Rechn.-Nr.</span><span class="v"><code>${escapeHtml(doc.reference)}</code></span></div>` : ""}
        ${doc.amount_eur != null ? `<div class="detail-kv"><span class="k">Betrag</span><span class="v"><strong>${escapeHtml(formatMoney(doc.amount_eur, "EUR"))}</strong></span></div>` : ""}
        <div class="detail-kv"><span class="k">Datei</span><span class="v"><code>${escapeHtml(doc.filename)}</code> (${escapeHtml(formatSize(doc.file_size))}${doc.pages ? `, ${doc.pages} S.` : ""})</span></div>
        <div class="detail-kv"><span class="k">Original-Pfad</span><span class="v"><code style="font-size:11px;word-break:break-all;">${escapeHtml(doc.source_path || "–")}</code></span></div>
      </div>
      ${
        doc.summary
          ? `<div class="detail-section">
              <h3>Zusammenfassung</h3>
              <p class="subtitle" style="line-height:1.45;">${escapeHtml(doc.summary)}</p>
            </div>`
          : ""
      }
      <div class="detail-section">
        <h3>Notizen</h3>
        <textarea id="evf-doc-notes-input" rows="2" style="width:100%;" placeholder="Eigene Notiz zu diesem Dokument …">${escapeHtml(doc.notes || "")}</textarea>
        <div class="btn-row-compact" style="margin-top:6px;">
          <button type="button" class="btn btn-secondary btn-sm" id="btn-evf-doc-save-notes">Notiz speichern</button>
        </div>
      </div>
      ${
        doc.file_exists && doc.filename.toLowerCase().endsWith(".pdf")
          ? `<div class="detail-section">
              <h3>PDF-Vorschau</h3>
              <iframe src="${escapeHtml(doc.api_url)}" title="${escapeHtml(doc.filename)}" style="width:100%;height:420px;border:1px solid var(--border);border-radius:6px;background:#fff;"></iframe>
            </div>`
          : ""
      }
    `;

    document.getElementById("btn-evf-doc-toggle-imp")?.addEventListener("click", async () => {
      await patchDoc(doc.doc_id, { important: !doc.important });
    });

    document.getElementById("btn-evf-doc-save-notes")?.addEventListener("click", async () => {
      const notesEl = document.getElementById("evf-doc-notes-input");
      await patchDoc(doc.doc_id, { notes: notesEl ? notesEl.value : "" });
    });
  }

  async function patchDoc(docId, body) {
    const pid = dlState.activeProvider;
    try {
      await shell().apiJson(`/api/dienstleister/${encodeURIComponent(pid)}/documents/${encodeURIComponent(docId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      await Promise.all([loadProviderDocs(pid), loadProviderOverview(pid)]);
      renderProviderDocs();
      shell().setStatus("ready", `${pid.toUpperCase()}-Dokument-Metadaten gespeichert.`);
    } catch (err) {
      shell().setStatus("error", `Speichern fehlgeschlagen: ${err.message || err}`);
    }
  }

  async function triggerRescan() {
    const pid = dlState.activeProvider;
    const label = pid.toUpperCase();
    shell().setStatus("working", `Scanne ${label}-Dokumentenordner (Read-Only) …`);
    try {
      const res = await shell().apiJson(`/api/dienstleister/${encodeURIComponent(pid)}/documents/rescan`, {
        method: "POST",
      });
      dlState.lastRescan[pid] = res;
      await Promise.all([loadProviders(), loadProviderOverview(pid), loadProviderDocs(pid)]);
      renderProviderUpdate();
      renderProviderDocs();
      renderProviderOverview();
      shell().setStatus(
        "ready",
        `${label}-Scan abgeschlossen: ${res.scanned_files} Dateien (${res.inserted} neu, ${res.important_count} wichtig).`
      );
    } catch (err) {
      shell().setStatus("error", `${label}-Scan fehlgeschlagen: ${err.message || err}`);
    }
  }

  // ---------- Event Bindings ----------

  function bindEvents() {
    els.btnProvidersRefresh?.addEventListener("click", async () => {
      await loadProviders();
      renderProviders();
    });

    els.btnEvfGoDocs?.addEventListener("click", () => shell().switchView(`dl-${dlState.activeProvider}-dokumente`));
    els.btnEvfGoUpdate?.addEventListener("click", () => shell().switchView(`dl-${dlState.activeProvider}-update`));
    els.btnEvfRefresh?.addEventListener("click", async () => {
      await loadProviderOverview(dlState.activeProvider);
      renderProviderOverview();
    });

    els.btnEvfUpdateBack?.addEventListener("click", () => shell().switchView(`dl-${dlState.activeProvider}`));
    els.btnEvfUpdateRescan?.addEventListener("click", triggerRescan);

    els.btnEvfDocsBack?.addEventListener("click", () => shell().switchView(`dl-${dlState.activeProvider}`));
    els.btnEvfDocsRescan?.addEventListener("click", triggerRescan);

    els.filterImportant?.addEventListener("change", async () => {
      await loadProviderDocs(dlState.activeProvider);
      renderProviderDocs();
    });
    els.filterCategory?.addEventListener("change", async () => {
      await loadProviderDocs(dlState.activeProvider);
      renderProviderDocs();
    });
    els.filterQuery?.addEventListener("input", () => {
      clearTimeout(dlState.filterTimer);
      dlState.filterTimer = setTimeout(async () => {
        await loadProviderDocs(dlState.activeProvider);
        renderProviderDocs();
      }, 180);
    });
    els.btnFilterReset?.addEventListener("click", async () => {
      if (els.filterQuery) els.filterQuery.value = "";
      if (els.filterCategory) els.filterCategory.value = "all";
      if (els.filterImportant) els.filterImportant.checked = true;
      await loadProviderDocs(dlState.activeProvider);
      renderProviderDocs();
    });
  }

  // ---------- Lifecycle ----------

  window.HomeOfficeDienstleister = {
    async onActivateProviders() {
      await loadProviders();
      renderProviders();
    },
    async onActivateProviderOverview(providerId = "evf") {
      dlState.activeProvider = providerId;
      await loadProviderOverview(providerId);
      renderProviderOverview();
    },
    async onActivateProviderUpdate(providerId = "evf") {
      dlState.activeProvider = providerId;
      if (!dlState.overviews[providerId]) await loadProviderOverview(providerId);
      renderProviderUpdate();
    },
    async onActivateProviderDocs(providerId = "evf") {
      dlState.activeProvider = providerId;
      dlState.selectedDocId = null;
      if (!dlState.overviews[providerId]) await loadProviderOverview(providerId);
      await loadProviderDocs(providerId);
      renderProviderDocs();
    },
    // Backwards-compatible aliases
    async onActivateEvfOverview() {
      return this.onActivateProviderOverview("evf");
    },
    async onActivateEvfUpdate() {
      return this.onActivateProviderUpdate("evf");
    },
    async onActivateEvfDocs() {
      return this.onActivateProviderDocs("evf");
    },
    loadProviders,
  };

  bindEvents();
  setTimeout(() => {
    loadProviders();
  }, 250);
})();

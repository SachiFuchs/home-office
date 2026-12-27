/* Home-Office Versicherungen (Liste, uniVersa Übersicht, Vertrag, Abrechnungen, Vertrags-Infos & Import) */

(() => {
  "use strict";

  const SETTLEMENT_STATUS_LABELS = {
    open: "Offen",
    reimbursed: "Erstattet",
    partial: "Teilerstattet",
    deductible: "Selbstbeteiligung",
    rejected: "Abgelehnt",
    unknown: "Unbekannt",
  };

  const RULE_FLAG_LABELS = {
    direct_payout: "Direktzahlung",
    offset_applied: "Verrechnung",
    deductible_applied: "Selbstbeteiligung",
    goae_correction: "GOÄ-Korrektur",
    exclusion_or_correction: "Ausschluss",
    tariff_own_share: "Tarifl. Eigenanteil",
    bre_deferred: "BRE-Zurückstellung",
    duplicate: "Duplikat",
    cancellation_reprocessed: "Storno/Nachbearb.",
    preventive_care: "Vorsorge",
    tariff_change_waiting_period: "Wartezeit",
    generic_hint: "Generikum",
    goodwill_payment: "Kulanz",
    reconciliation_mismatch: "Summenabweichung",
  };

  const SUBTYPE_LABELS = {
    beitragsanpassung: "Beitragsanpassung",
    police: "Police",
    nachtrag: "Nachtrag",
    steuerbescheinigung: "Steuer (§ 10 EStG)",
    sonstiges: "Sonstiges",
  };

  const INTERVAL_LABELS = {
    monthly: "Monatlich",
    quarterly: "Vierteljährlich",
    semiannual: "Halbjährlich",
    annual: "Jährlich",
  };

  const GROUP_LABELS = {
    krankenversicherung: "Krankenversicherungen",
    sachversicherung: "Sachversicherungen",
    lebensversicherung: "Lebens- und Rentenversicherungen",
  };

  const insState = {
    providers: [],
    groupFilter: null, // null | "krankenversicherung" | "sachversicherung" | "lebensversicherung"
    selectedProviderId: "universa",
    provider: "universa",
    category: "abrechnung", // "abrechnung" | "vertragsdokument"
    documents: [],
    selectedDocId: null,
    config: null,
    contractPayload: null,
    filterTimer: null,
    importState: null,
    viewport: { width: 1280, height: 820 },
    ws: null,
    wsReconnectTimer: null,
  };

  const els = {
    navCatBtns: () => Array.from(document.querySelectorAll("[data-ins-category]")),
    navProvidersCount: document.getElementById("nav-versicherungen-count"),
    navKrankenCount: document.getElementById("nav-ins-kranken-count"),
    navSachCount: document.getElementById("nav-ins-sach-count"),
    navLebenCount: document.getElementById("nav-ins-leben-count"),
    navUniversaWarn: document.getElementById("nav-universa-warn"),
    navUniversaTotalCount: document.getElementById("nav-universa-total-count"),
    navAbrCount: document.getElementById("nav-universa-abr-count"),
    navVerCount: document.getElementById("nav-universa-ver-count"),

    // Providers list
    providersSubtitle: document.getElementById("ins-providers-subtitle"),
    providersList: document.getElementById("ins-providers-list"),
    providersDetailsBody: document.getElementById("ins-providers-details-body"),

    // uniVersa overview
    universaOverviewSubtitle: document.getElementById("universa-overview-subtitle"),
    universaFreshnessBanner: document.getElementById("universa-freshness-banner"),
    universaOverviewKpis: document.getElementById("universa-overview-kpis"),
    universaOverviewShortcuts: document.getElementById("universa-overview-shortcuts"),
    universaOverviewDetailsBody: document.getElementById("universa-overview-details-body"),
    btnUniversaQuickImport: document.getElementById("btn-universa-quick-import"),
    btnUniversaQuickScan: document.getElementById("btn-universa-quick-scan"),
    btnUniversaQuickConfig: document.getElementById("btn-universa-quick-config"),
    btnUniversaCardImport: document.getElementById("btn-universa-card-import"),
    btnUniversaCardScan: document.getElementById("btn-universa-card-scan"),
    btnImportUniversaBack: document.getElementById("btn-import-universa-back"),

    // uniVersa Vertrag
    contractSubtitle: document.getElementById("universa-contract-subtitle"),
    contractForm: document.getElementById("universa-contract-form"),
    contractDetailsBody: document.getElementById("universa-contract-details-body"),
    btnContractApplyDerived: document.getElementById("btn-contract-apply-derived"),
    contractPolicyNumber: document.getElementById("contract-policy-number"),
    contractPolicyholder: document.getElementById("contract-policyholder"),
    contractTariff: document.getElementById("contract-tariff"),
    contractStart: document.getElementById("contract-start"),
    contractMonthly: document.getElementById("contract-monthly"),
    contractSubsidy: document.getElementById("contract-subsidy"),
    contractDeductible: document.getElementById("contract-deductible"),
    contractInterval: document.getElementById("contract-interval"),
    contractContact: document.getElementById("contract-contact"),
    contractNotes: document.getElementById("contract-notes"),
    contractSaveFeedback: document.getElementById("contract-save-feedback"),

    // Docs list & split view
    viewTitle: document.getElementById("ins-view-title"),
    viewSubtitle: document.getElementById("ins-view-subtitle"),
    btnConfig: document.getElementById("btn-ins-config"),
    btnScan: document.getElementById("btn-ins-scan"),
    filterQuery: document.getElementById("ins-filter-query"),
    filterStatus: document.getElementById("ins-filter-status"),
    filterReview: document.getElementById("ins-filter-review"),
    btnFilterReset: document.getElementById("btn-ins-filter-reset"),
    docList: document.getElementById("ins-doc-list"),
    sumLabel1: document.getElementById("ins-sum-label-1"),
    sumVal1: document.getElementById("ins-sum-val-1"),
    sumLabel2: document.getElementById("ins-sum-label-2"),
    sumVal2: document.getElementById("ins-sum-val-2"),
    sumLabel3: document.getElementById("ins-sum-label-3"),
    sumVal3: document.getElementById("ins-sum-val-3"),
    sumItem4: document.getElementById("ins-sum-item-4"),
    sumLabel4: document.getElementById("ins-sum-label-4"),
    sumVal4: document.getElementById("ins-sum-val-4"),

    detailTitle: document.getElementById("ins-detail-title"),
    detailPath: document.getElementById("ins-detail-path"),
    openExternal: document.getElementById("ins-open-external"),
    splitContainer: document.getElementById("ins-split"),
    metaPane: document.getElementById("ins-meta-pane"),
    splitHandle: document.getElementById("ins-split-handle"),
    metaEmpty: document.getElementById("ins-meta-empty"),
    metaForm: document.getElementById("ins-meta-form"),
    editId: document.getElementById("ins-edit-id"),
    editCategory: document.getElementById("ins-edit-category"),
    editDate: document.getElementById("ins-edit-date"),
    editTitle: document.getElementById("ins-edit-title"),
    sectionSettlement: document.getElementById("ins-section-settlement"),
    editSNumber: document.getElementById("ins-edit-s-number"),
    editSStatus: document.getElementById("ins-edit-s-status"),
    editSSubmitted: document.getElementById("ins-edit-s-submitted"),
    editSReimbursed: document.getElementById("ins-edit-s-reimbursed"),
    editSOwnShare: document.getElementById("ins-edit-s-ownshare"),
    editSAerzteId: document.getElementById("ins-edit-s-aerzte-id"),
    editSTxnId: document.getElementById("ins-edit-s-txn-id"),
    settlementPositionsBox: document.getElementById("ins-settlement-positions-box"),
    sectionContract: document.getElementById("ins-section-contract"),
    editSubtype: document.getElementById("ins-edit-subtype"),
    editCEffective: document.getElementById("ins-edit-c-effective"),
    editCPolicy: document.getElementById("ins-edit-c-policy"),
    editCTariff: document.getElementById("ins-edit-c-tariff"),
    editCMonthly: document.getElementById("ins-edit-c-monthly"),
    editCSubsidy: document.getElementById("ins-edit-c-subsidy"),
    editNotes: document.getElementById("ins-edit-notes"),
    editNeedsReview: document.getElementById("ins-edit-needs-review"),
    editSourcePath: document.getElementById("ins-edit-source-path"),
    saveFeedback: document.getElementById("ins-save-feedback"),
    pdfEmpty: document.getElementById("ins-pdf-empty"),
    pdfFrame: document.getElementById("ins-pdf-frame"),
    imgPreview: document.getElementById("ins-img-preview"),

    cfgModal: document.getElementById("ins-config-modal"),
    cfgForm: document.getElementById("ins-config-form"),
    cfgSourceRoot: document.getElementById("ins-cfg-source-root"),
    btnCfgClose: document.getElementById("btn-ins-cfg-close"),
    btnCfgCancel: document.getElementById("btn-ins-cfg-cancel"),

    // Import uniVersa
    impStatusPill: document.getElementById("universa-import-status-pill"),
    portalCategory: document.getElementById("universa-portal-category"),
    optExternal: document.getElementById("opt-universa-external"),
    btnStart: document.getElementById("btn-universa-start"),
    btnPlaceholderStart: document.getElementById("btn-universa-placeholder-start"),
    btnImpScan: document.getElementById("btn-universa-scan"),
    btnClose: document.getElementById("btn-universa-close"),
    btnCancel: document.getElementById("btn-universa-cancel"),
    instructionText: document.getElementById("universa-instruction-text"),
    downloadsCard: document.getElementById("universa-downloads-card"),
    downloadsCount: document.getElementById("universa-downloads-count"),
    downloadsList: document.getElementById("universa-downloads-list"),
    stepList: document.getElementById("universa-step-list"),
    logBox: document.getElementById("universa-log-box"),
    uploadCategory: document.getElementById("universa-upload-category"),
    uploadFiles: document.getElementById("universa-upload-files"),
    btnUpload: document.getElementById("btn-universa-upload"),
    btnDirectScan: document.getElementById("btn-universa-direct-scan"),
    uploadFeedback: document.getElementById("universa-upload-feedback"),
    browserCanvas: document.getElementById("universa-browser-canvas"),
    browserPlaceholder: document.getElementById("universa-browser-placeholder"),
    browserUrlBar: document.getElementById("universa-browser-url-bar"),
    browserConnPill: document.getElementById("universa-browser-conn-pill"),
    btnBrowserBack: document.getElementById("btn-universa-browser-back"),
    btnBrowserReload: document.getElementById("btn-universa-browser-reload"),
  };

  function shell() {
    return window.HomeOfficeShell;
  }

  function getUniversaProvider() {
    return insState.providers.find((p) => p.id === "universa") || null;
  }

  // ---------- Providers & Badges ----------

  async function loadProviders() {
    try {
      const data = await shell().apiJson("/api/versicherungen/providers");
      insState.providers = data.providers || [];
      if (els.navProvidersCount) els.navProvidersCount.textContent = String(insState.providers.length);
      if (els.navKrankenCount) {
        els.navKrankenCount.textContent = String(
          insState.providers.filter((p) => p.insurance_type === "krankenversicherung").length
        );
      }
      if (els.navSachCount) {
        els.navSachCount.textContent = String(
          insState.providers.filter((p) => p.insurance_type === "sachversicherung").length
        );
      }
      if (els.navLebenCount) {
        els.navLebenCount.textContent = String(
          insState.providers.filter((p) => p.insurance_type === "lebensversicherung").length
        );
      }
      const uv = getUniversaProvider();
      if (uv) {
        const byCat = uv.by_category || {};
        if (els.navUniversaTotalCount) els.navUniversaTotalCount.textContent = String(uv.document_count ?? 0);
        if (els.navAbrCount) els.navAbrCount.textContent = String(byCat.abrechnung ?? 0);
        if (els.navVerCount) els.navVerCount.textContent = String(byCat.vertragsdokument ?? 0);
        if (els.navUniversaWarn) {
          els.navUniversaWarn.hidden = !uv.is_stale;
          els.navUniversaWarn.title = uv.last_updated
            ? `Letzter uniVersa-Update: ${shell().formatDateTime(uv.last_updated)} (> 1 Tag alt)`
            : "uniVersa wurde noch nie aktualisiert";
        }
      }
    } catch {
      // ignore on startup
    }
  }

  function renderProvidersList() {
    if (!els.providersList) return;
    const { escapeHtml, formatDateTime, formatAgeHint } = shell();
    const visible = insState.groupFilter
      ? insState.providers.filter((p) => p.insurance_type === insState.groupFilter)
      : insState.providers;
    const activeCount = visible.filter((p) => p.implemented).length;
    const groupPrefix = insState.groupFilter ? `${GROUP_LABELS[insState.groupFilter] || insState.groupFilter} · ` : "";
    els.providersSubtitle.textContent = `${groupPrefix}${activeCount} aktiv · ${visible.length - activeCount} geplant`;

    const rowsHtml = visible
      .map((p) => {
        const selected = p.id === insState.selectedProviderId ? "selected" : "";
        let statusHtml = "";
        if (!p.implemented) {
          statusHtml = `<span class="pill pill-muted">${escapeHtml(p.status_label)}</span>`;
        } else if (p.is_stale) {
          statusHtml = `<span class="pill pill-warn">⚠ Veraltet</span>`;
        } else {
          statusHtml = `<span class="pill pill-ok">Aktuell</span>`;
        }

        const updateHtml = p.implemented
          ? `<div class="acc-update-main">${escapeHtml(formatDateTime(p.last_updated))}</div>
             <div class="acc-update-sub">${escapeHtml(formatAgeHint(p.age_hours))}</div>`
          : `<div class="acc-update-sub">${escapeHtml(p.status_label)}</div>`;

        const actionBtn = p.implemented
          ? `<div style="margin-top:4px;"><a href="#ins-${escapeHtml(p.id)}" class="account-link-btn" data-open-provider="${escapeHtml(p.id)}">Öffnen →</a></div>`
          : `<div class="acc-update-sub">Später</div>`;

        return `
          <tr class="${selected}" data-provider-row="${escapeHtml(p.id)}">
            <td>
              <div class="acc-name-main">${escapeHtml(p.name)}</div>
              <div class="acc-name-sub">${escapeHtml(p.insurance_type_label || p.insurance_type)}</div>
            </td>
            <td>
              ${updateHtml}
              <div style="margin-top:3px;">${statusHtml}</div>
            </td>
            <td class="col-right">
              <div><strong>${p.implemented ? `${escapeHtml(String(p.document_count ?? 0))} Dok.` : "–"}</strong></div>
              ${actionBtn}
            </td>
          </tr>
        `;
      })
      .join("");

    els.providersList.innerHTML = `
      <table class="accounts-table">
        <thead>
          <tr>
            <th>Versicherung</th>
            <th>Update / Status</th>
            <th class="col-right">Dokumente</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    `;

    els.providersList.querySelectorAll("tr[data-provider-row]").forEach((row) => {
      row.addEventListener("click", () => {
        const pid = row.getAttribute("data-provider-row");
        insState.selectedProviderId = pid;
        els.providersList.querySelectorAll("tr[data-provider-row]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-provider-row") === pid);
        });
        const prov = insState.providers.find((p) => p.id === pid);
        if (prov) renderProviderDetails(prov);
      });
      row.addEventListener("dblclick", () => {
        const pid = row.getAttribute("data-provider-row");
        if (pid === "universa") {
          shell().switchView("ins-universa");
        } else if (pid === "standard-life") {
          shell().switchView("ins-standard-life");
        } else if (pid === "allianz") {
          shell().switchView("ins-allianz");
        } else if (pid === "bmw-altersvorsorge") {
          shell().switchView("ins-bmw-altersvorsorge");
        } else if (pid === "rentenversicherung-bfa") {
          shell().switchView("ins-rentenversicherung-bfa");
        } else if (pid === "huk") {
          shell().switchView("ins-huk");
        }
      });
    });

    els.providersList.querySelectorAll("[data-open-provider]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const pid = link.getAttribute("data-open-provider");
        if (pid === "universa") {
          shell().switchView("ins-universa");
        } else if (pid === "standard-life") {
          shell().switchView("ins-standard-life");
        } else if (pid === "allianz") {
          shell().switchView("ins-allianz");
        } else if (pid === "bmw-altersvorsorge") {
          shell().switchView("ins-bmw-altersvorsorge");
        } else if (pid === "rentenversicherung-bfa") {
          shell().switchView("ins-rentenversicherung-bfa");
        } else if (pid === "huk") {
          shell().switchView("ins-huk");
        }
      });
    });

    const active = visible.find((p) => p.id === insState.selectedProviderId) || visible[0];
    if (active) {
      insState.selectedProviderId = active.id;
      renderProviderDetails(active);
    }
  }

  function renderProviderDetails(p) {
    if (!els.providersDetailsBody) return;
    const { escapeHtml, formatMoney, formatDateTime, formatAgeHint } = shell();
    if (!p.implemented) {
      const folderLine = p.source_root
        ? `<p class="subtitle" style="margin-top:8px;">Dokumente: <code>${escapeHtml(p.source_root)}</code> ${p.source_exists ? "✓" : "(Ordner nicht gefunden)"}</p>`
        : "";
      els.providersDetailsBody.innerHTML = `
        <div class="placeholder-card">
          <h3>${escapeHtml(p.name)}</h3>
          <p>Diese Versicherung (${escapeHtml(p.insurance_type_label || p.insurance_type)}) ist in der Navigation angelegt (${escapeHtml(p.status_label)}).</p>
          ${folderLine}
          <div><span class="pill pill-muted">${escapeHtml(p.status_label)}</span></div>
        </div>
      `;
      return;
    }

    if (p.id === "huk") {
      const annual =
        p.annual_contribution_eur !== null && p.annual_contribution_eur !== undefined
          ? `${formatMoney(p.annual_contribution_eur, "EUR")} / Jahr`
          : "–";
      const sfTxt = [p.sf_liability, p.sf_kasko].filter(Boolean).join(" / ") || "–";
      const teleTxt =
        p.telematik_bonus_pct !== null && p.telematik_bonus_pct !== undefined
          ? `${p.telematik_bonus_pct} % Bonus`
          : "–";

      els.providersDetailsBody.innerHTML = `
        <div class="detail-hero">
          <div>
            <div class="detail-amount">${escapeHtml(annual)}</div>
            <div class="detail-counterparty-title">${escapeHtml(p.name)}${p.policy_number ? ` · Vertrag ${escapeHtml(p.policy_number)}` : ""}</div>
            <div class="subtitle">${escapeHtml(p.insurance_type_label || p.insurance_type)}${p.vehicle_label ? ` · ${escapeHtml(p.vehicle_label)}` : ""}</div>
          </div>
          <div><span class="pill pill-ok">✓ Aktiv</span></div>
        </div>

        <div class="detail-section">
          <h3>Schnellaufrufe</h3>
          <div class="btn-row">
            <button type="button" class="btn btn-primary btn-sm" id="btn-prov-open-huk-overview">HUK24 Übersicht →</button>
            <button type="button" class="btn btn-secondary btn-sm" id="btn-prov-open-huk-docs">Dokumente</button>
            <button type="button" class="btn btn-ghost btn-sm" id="btn-prov-open-huk-update">Update</button>
          </div>
        </div>

        <div class="detail-section">
          <h3>Kennzahlen</h3>
          <div class="detail-kv"><span class="k">Jahresbeitrag (ab 2027)</span><span class="v">${escapeHtml(annual)}</span></div>
          <div class="detail-kv"><span class="k">Fahrzeug</span><span class="v">${escapeHtml(p.vehicle_label || "–")}</span></div>
          <div class="detail-kv"><span class="k">SF-Klassen (HP / VK)</span><span class="v">${escapeHtml(sfTxt)}</span></div>
          <div class="detail-kv"><span class="k">Telematik Plus</span><span class="v">${escapeHtml(teleTxt)}</span></div>
          <div class="detail-kv"><span class="k">Dokumente (wichtig / gesamt)</span><span class="v">${escapeHtml(String(p.important_document_count ?? 0))} / ${escapeHtml(String(p.document_count ?? 0))}</span></div>
        </div>
      `;
      const btnHuk = document.getElementById("btn-prov-open-huk-overview");
      const btnHukDocs = document.getElementById("btn-prov-open-huk-docs");
      const btnHukUpd = document.getElementById("btn-prov-open-huk-update");
      if (btnHuk) btnHuk.addEventListener("click", () => shell().switchView("ins-huk"));
      if (btnHukDocs) btnHukDocs.addEventListener("click", () => shell().switchView("huk-dokumente"));
      if (btnHukUpd) btnHukUpd.addEventListener("click", () => shell().switchView("huk-update"));
      return;
    }

    if (p.id === "standard-life") {
      const statusPill = p.is_stale
        ? `<span class="pill pill-warn">⚠ Update älter als 1 Tag</span>`
        : `<span class="pill pill-ok">✓ Aktuell</span>`;
      const surrender =
        p.surrender_value_eur !== null && p.surrender_value_eur !== undefined
          ? formatMoney(p.surrender_value_eur, "EUR")
          : "–";
      const guaranteed =
        p.guaranteed_maturity_value_eur !== null && p.guaranteed_maturity_value_eur !== undefined
          ? formatMoney(p.guaranteed_maturity_value_eur, "EUR")
          : "–";
      const ret =
        p.avg_annual_return_percent !== null && p.avg_annual_return_percent !== undefined
          ? `${String(p.avg_annual_return_percent).replace(".", ",")} % p.a.`
          : "–";

      els.providersDetailsBody.innerHTML = `
        <div class="detail-hero">
          <div>
            <div class="detail-amount amount-pos">${escapeHtml(surrender)}</div>
            <div class="detail-counterparty-title">${escapeHtml(p.name)}${p.policy_number ? ` · Vertrag ${escapeHtml(p.policy_number)}` : ""}</div>
            <div class="subtitle">${escapeHtml(p.insurance_type_label || p.insurance_type)} · Rückkaufswert</div>
          </div>
          <div>${statusPill}</div>
        </div>

        <div class="detail-section">
          <h3>Schnellaufrufe</h3>
          <div class="btn-row">
            <button type="button" class="btn btn-primary btn-sm" id="btn-prov-open-sl-overview">Standard Life Übersicht →</button>
            <button type="button" class="btn btn-secondary btn-sm" id="btn-prov-open-sl-import">↓ Portal-Import</button>
          </div>
        </div>

        <div class="detail-section">
          <h3>Kennzahlen</h3>
          <div class="detail-kv"><span class="k">Garantierte Ablaufleistung</span><span class="v">${escapeHtml(guaranteed)}</span></div>
          <div class="detail-kv"><span class="k">Ø Rendite</span><span class="v">${escapeHtml(ret)}</span></div>
          <div class="detail-kv"><span class="k">Lokale Dokumente</span><span class="v">${escapeHtml(String(p.document_count ?? 0))}</span></div>
          <div class="detail-kv"><span class="k">Letzter Abruf</span><span class="v">${escapeHtml(formatDateTime(p.last_updated))} (${escapeHtml(formatAgeHint(p.age_hours))})</span></div>
        </div>
      `;
      const btnOv = document.getElementById("btn-prov-open-sl-overview");
      const btnImp = document.getElementById("btn-prov-open-sl-import");
      if (btnOv) btnOv.addEventListener("click", () => shell().switchView("ins-standard-life"));
      if (btnImp) btnImp.addEventListener("click", () => shell().switchView("import-standard-life"));
      return;
    }

    if (p.id === "allianz") {
      const guaranteed =
        p.guaranteed_maturity_value_eur !== null && p.guaranteed_maturity_value_eur !== undefined
          ? formatMoney(p.guaranteed_maturity_value_eur, "EUR")
          : "–";
      const possible =
        p.possible_maturity_value_eur !== null && p.possible_maturity_value_eur !== undefined
          ? formatMoney(p.possible_maturity_value_eur, "EUR")
          : "–";
      const surrender =
        p.surrender_value_eur !== null && p.surrender_value_eur !== undefined
          ? formatMoney(p.surrender_value_eur, "EUR")
          : "–";

      els.providersDetailsBody.innerHTML = `
        <div class="detail-hero">
          <div>
            <div class="detail-amount amount-pos">${escapeHtml(guaranteed)}</div>
            <div class="detail-counterparty-title">${escapeHtml(p.name)}${p.policy_number ? ` · Vertrag ${escapeHtml(p.policy_number)}` : ""}</div>
            <div class="subtitle">${escapeHtml(p.insurance_type_label || p.insurance_type)} · Erreichtes garantiertes Kapital (Stand ${escapeHtml(p.as_of_date || "–")})</div>
          </div>
          <div><span class="pill pill-ok">✓ Aktiv</span></div>
        </div>

        <div class="detail-section">
          <h3>Schnellaufrufe</h3>
          <div class="btn-row">
            <button type="button" class="btn btn-primary btn-sm" id="btn-prov-open-az-overview">Allianz Übersicht →</button>
          </div>
        </div>

        <div class="detail-section">
          <h3>Kennzahlen</h3>
          <div class="detail-kv"><span class="k">Erreichtes garant. Kapital</span><span class="v">${escapeHtml(guaranteed)}</span></div>
          <div class="detail-kv"><span class="k">Mögliche Gesamtleistung</span><span class="v">${escapeHtml(possible)}</span></div>
          <div class="detail-kv"><span class="k">Rückkaufswert</span><span class="v">${escapeHtml(surrender)}</span></div>
          <div class="detail-kv"><span class="k">Lokale Dokumente</span><span class="v">${escapeHtml(String(p.document_count ?? 0))}</span></div>
        </div>
      `;
      const btnAz = document.getElementById("btn-prov-open-az-overview");
      if (btnAz) btnAz.addEventListener("click", () => shell().switchView("ins-allianz"));
      return;
    }

    if (p.id === "rentenversicherung-bfa") {
      const projected =
        p.projected_pension_eur !== null && p.projected_pension_eur !== undefined
          ? `${formatMoney(p.projected_pension_eur, "EUR")} / Monat`
          : "–";
      const current =
        p.current_pension_entitlement_eur !== null && p.current_pension_entitlement_eur !== undefined
          ? `${formatMoney(p.current_pension_entitlement_eur, "EUR")} / Monat`
          : "–";
      const disability =
        p.full_disability_pension_eur !== null && p.full_disability_pension_eur !== undefined
          ? `${formatMoney(p.full_disability_pension_eur, "EUR")} / Monat`
          : "–";
      const ep =
        p.earnings_points !== null && p.earnings_points !== undefined
          ? `${Number(p.earnings_points).toLocaleString("de-DE", { minimumFractionDigits: 4, maximumFractionDigits: 4 })} EP`
          : "–";

      els.providersDetailsBody.innerHTML = `
        <div class="detail-hero">
          <div>
            <div class="detail-amount amount-pos">${escapeHtml(projected)}</div>
            <div class="detail-counterparty-title">${escapeHtml(p.name)}${p.insurance_number ? ` · ${escapeHtml(p.insurance_number)}` : ""}</div>
            <div class="subtitle">${escapeHtml(p.insurance_type_label || p.insurance_type)} · Regelaltersrente ab ${escapeHtml(p.regular_retirement_date || "–")} (Daten bis ${escapeHtml(p.as_of_date || "–")})</div>
          </div>
          <div><span class="pill pill-ok">✓ Aktiv</span></div>
        </div>

        <div class="detail-section">
          <h3>Schnellaufrufe</h3>
          <div class="btn-row">
            <button type="button" class="btn btn-primary btn-sm" id="btn-prov-open-rv-overview">Rentenversicherung Übersicht →</button>
          </div>
        </div>

        <div class="detail-section">
          <h3>Kennzahlen</h3>
          <div class="detail-kv"><span class="k">Künftige Regelaltersrente</span><span class="v">${escapeHtml(projected)}</span></div>
          <div class="detail-kv"><span class="k">Bisher erreichte Rente</span><span class="v">${escapeHtml(current)}</span></div>
          <div class="detail-kv"><span class="k">Volle Erwerbsminderung</span><span class="v">${escapeHtml(disability)}</span></div>
          <div class="detail-kv"><span class="k">Entgeltpunkte</span><span class="v">${escapeHtml(ep)}</span></div>
          <div class="detail-kv"><span class="k">Lokale Dokumente</span><span class="v">${escapeHtml(String(p.document_count ?? 0))}</span></div>
        </div>
      `;
      const btnRv = document.getElementById("btn-prov-open-rv-overview");
      if (btnRv) btnRv.addEventListener("click", () => shell().switchView("ins-rentenversicherung-bfa"));
      return;
    }

    if (p.id === "bmw-altersvorsorge") {
      const totalBal =
        p.total_balance_eur !== null && p.total_balance_eur !== undefined
          ? formatMoney(p.total_balance_eur, "EUR")
          : "–";
      const totalContrib =
        p.total_contributions_eur !== null && p.total_contributions_eur !== undefined
          ? formatMoney(p.total_contributions_eur, "EUR")
          : "–";
      const totalPerf =
        p.total_performance_eur !== null && p.total_performance_eur !== undefined
          ? formatMoney(p.total_performance_eur, "EUR")
          : "–";
      const totalGuar =
        p.total_guaranteed_eur !== null && p.total_guaranteed_eur !== undefined
          ? formatMoney(p.total_guaranteed_eur, "EUR")
          : "–";

      els.providersDetailsBody.innerHTML = `
        <div class="detail-hero">
          <div>
            <div class="detail-amount amount-pos">${escapeHtml(totalBal)}</div>
            <div class="detail-counterparty-title">${escapeHtml(p.name)}${p.personal_number ? ` · Personalnr. ${escapeHtml(p.personal_number)}` : ""}</div>
            <div class="subtitle">${escapeHtml(p.insurance_type_label || p.insurance_type)} · Gesamtguthaben (Stand ${escapeHtml(p.as_of_date || "–")})</div>
          </div>
          <div><span class="pill pill-ok">✓ Aktiv</span></div>
        </div>

        <div class="detail-section">
          <h3>Schnellaufrufe</h3>
          <div class="btn-row">
            <button type="button" class="btn btn-primary btn-sm" id="btn-prov-open-bmw-overview">BMW Altersvorsorge Übersicht →</button>
          </div>
        </div>

        <div class="detail-section">
          <h3>Kennzahlen (3 Bausteine)</h3>
          <div class="detail-kv"><span class="k">Gesamtguthaben</span><span class="v">${escapeHtml(totalBal)}</span></div>
          <div class="detail-kv"><span class="k">Einzahlungen gesamt</span><span class="v">${escapeHtml(totalContrib)}</span></div>
          <div class="detail-kv"><span class="k">Wertentwicklung</span><span class="v">${escapeHtml(totalPerf)}</span></div>
          <div class="detail-kv"><span class="k">Garantieleistung</span><span class="v">${escapeHtml(totalGuar)}</span></div>
          <div class="detail-kv"><span class="k">Lokale Dokumente</span><span class="v">${escapeHtml(String(p.document_count ?? 0))}</span></div>
        </div>
      `;
      const btnBmw = document.getElementById("btn-prov-open-bmw-overview");
      if (btnBmw) btnBmw.addEventListener("click", () => shell().switchView("ins-bmw-altersvorsorge"));
      return;
    }

    const s = p.settlements || {};
    const c = p.contracts || {};
    const ci = p.contract_info || {};
    const monthly = ci.monthly_contribution ?? c.latest_monthly_contribution;
    const statusPill = p.is_stale
      ? `<span class="pill pill-warn">⚠ Update älter als 1 Tag</span>`
      : `<span class="pill pill-ok">✓ Aktuell</span>`;

    els.providersDetailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount">${monthly !== null && monthly !== undefined ? `${escapeHtml(formatMoney(monthly, "EUR"))}/Mt.` : `${p.document_count} Dok.`}</div>
          <div class="detail-counterparty-title">${escapeHtml(p.name)}</div>
          <div class="subtitle">${escapeHtml(p.insurance_type_label || p.insurance_type)}</div>
        </div>
        <div>${statusPill}</div>
      </div>

      <div class="detail-section">
        <h3>Schnellaufrufe</h3>
        <div class="btn-row">
          <button type="button" class="btn btn-primary btn-sm" id="btn-prov-open-overview">uniVersa Übersicht →</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-prov-open-vertrag">Vertrag</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-prov-open-abr">Abrechnungen</button>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-prov-open-import">↓ Portal / Upload</button>
        </div>
      </div>

      <div class="detail-section">
        <h3>Kennzahlen &amp; Aktualität</h3>
        <div class="kv-grid">
          <div class="kv-key">Letzter Update</div><div class="kv-val">${escapeHtml(formatDateTime(p.last_updated))} (${escapeHtml(formatAgeHint(p.age_hours))})</div>
          <div class="kv-key">Versicherungsnr.</div><div class="kv-val mono">${escapeHtml(ci.policy_number || "–")}</div>
          <div class="kv-key">Abrechnungen</div><div class="kv-val">${escapeHtml(String(s.count ?? 0))} (Erstattet: ${escapeHtml(formatMoney(s.reimbursed_total || 0, "EUR"))})</div>
          <div class="kv-key">Vertrags-Infos</div><div class="kv-val">${escapeHtml(String(c.count ?? 0))} Dokument(e)</div>
          <div class="kv-key">Zur Prüfung</div><div class="kv-val">${escapeHtml(String(p.needs_review_count ?? 0))}</div>
        </div>
      </div>
    `;

    const bind = (id, fn) => {
      const el = document.getElementById(id);
      if (el) el.addEventListener("click", fn);
    };
    bind("btn-prov-open-overview", () => shell().switchView("ins-universa"));
    bind("btn-prov-open-vertrag", () => shell().switchView("universa-vertrag"));
    bind("btn-prov-open-abr", () => openCategory("universa", "abrechnung"));
    bind("btn-prov-open-import", () => shell().switchView("import-universa"));
  }

  // ---------- uniVersa Übersicht ----------

  function renderUniversaOverview() {
    const uv = getUniversaProvider();
    if (!uv || !els.universaOverviewKpis) return;
    const { escapeHtml, formatMoney, formatDateTime, formatAgeHint, renderFreshnessBanner } = shell();

    const s = uv.settlements || {};
    const c = uv.contracts || {};
    const ci = uv.contract_info || {};
    const byCat = uv.by_category || {};
    const monthly = ci.monthly_contribution ?? c.latest_monthly_contribution;

    els.universaOverviewSubtitle.textContent = `Quelle: ${uv.source_root || "–"}${uv.source_exists ? "" : " (Ordner nicht gefunden)"}`;

    renderFreshnessBanner(els.universaFreshnessBanner, uv, {
      label: "uniVersa-Daten",
      actionLabel: "↻ Jetzt scannen",
      onAction: () => triggerScan(),
    });

    els.universaOverviewKpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Abrechnungen</span>
        <span class="kpi-value">${escapeHtml(String(byCat.abrechnung ?? 0))}</span>
        <span class="kpi-hint">Erstattet: ${escapeHtml(formatMoney(s.reimbursed_total || 0, "EUR"))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Monatsbeitrag</span>
        <span class="kpi-value">${monthly !== null && monthly !== undefined ? escapeHtml(formatMoney(monthly, "EUR")) : "–"}</span>
        <span class="kpi-hint">${escapeHtml(ci.tariff || c.latest_tariff || "Tarif noch nicht gepflegt")}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Vertrags-Infos</span>
        <span class="kpi-value">${escapeHtml(String(byCat.vertragsdokument ?? 0))}</span>
        <span class="kpi-hint">Zur Prüfung: ${escapeHtml(String(uv.needs_review_count ?? 0))}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Letzter Update</span>
        <span class="kpi-value">${escapeHtml(formatDateTime(uv.last_updated))}</span>
        <span class="kpi-hint">${escapeHtml(formatAgeHint(uv.age_hours))}</span>
      </div>
    `;

    els.universaOverviewShortcuts.innerHTML = `
      <button type="button" class="shortcut-row" data-uv-shortcut="vertrag">
        <div>
          <div class="shortcut-title">Vertrag</div>
          <div class="shortcut-sub">Vers.-Nr.: ${escapeHtml(ci.policy_number || "noch nicht hinterlegt")} · Tarif: ${escapeHtml(ci.tariff || c.latest_tariff || "–")}</div>
        </div>
        <span class="account-link-btn">Öffnen →</span>
      </button>
      <button type="button" class="shortcut-row" data-uv-shortcut="abrechnung">
        <div>
          <div class="shortcut-title">Abrechnungen</div>
          <div class="shortcut-sub">${byCat.abrechnung ?? 0} Dokument(e) · Eingereicht: ${escapeHtml(formatMoney(s.submitted_total || 0, "EUR"))}</div>
        </div>
        <span class="account-link-btn">Öffnen →</span>
      </button>
      <button type="button" class="shortcut-row" data-uv-shortcut="vertragsdokument">
        <div>
          <div class="shortcut-title">Vertrags-Infos</div>
          <div class="shortcut-sub">${byCat.vertragsdokument ?? 0} Vertragsdokument(e) · Policen, Beitragsanpassungen, Bescheinigungen</div>
        </div>
        <span class="account-link-btn">Öffnen →</span>
      </button>
    `;

    els.universaOverviewShortcuts.querySelectorAll("[data-uv-shortcut]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const target = btn.getAttribute("data-uv-shortcut");
        if (target === "vertrag") {
          shell().switchView("universa-vertrag");
        } else {
          openCategory("universa", target);
        }
      });
    });

    // Details pane summary
    const netOwn =
      monthly !== null && monthly !== undefined && ci.employer_subsidy !== null && ci.employer_subsidy !== undefined
        ? Number(monthly) - Number(ci.employer_subsidy)
        : null;

    els.universaOverviewDetailsBody.innerHTML = `
      <div class="detail-section">
        <h3>Vertrags-Kurzinfo</h3>
        <div class="kv-grid">
          <div class="kv-key">Versicherungsnr.</div><div class="kv-val mono">${escapeHtml(ci.policy_number || "–")}</div>
          <div class="kv-key">Versicherungsnehmer</div><div class="kv-val">${escapeHtml(ci.policyholder || "–")}</div>
          <div class="kv-key">Tarif</div><div class="kv-val">${escapeHtml(ci.tariff || c.latest_tariff || "–")}</div>
          <div class="kv-key">Monatsbeitrag</div><div class="kv-val">${monthly !== null && monthly !== undefined ? escapeHtml(formatMoney(monthly, "EUR")) : "–"}</div>
          <div class="kv-key">Eigenanteil / Monat</div><div class="kv-val">${netOwn !== null ? escapeHtml(formatMoney(netOwn, "EUR")) : "–"}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Abrechnungen gesamt</h3>
        <div class="kv-grid">
          <div class="kv-key">Anzahl</div><div class="kv-val">${escapeHtml(String(s.count ?? 0))} (davon offen: ${escapeHtml(String(s.open_count ?? 0))})</div>
          <div class="kv-key">Eingereicht</div><div class="kv-val">${escapeHtml(formatMoney(s.submitted_total || 0, "EUR"))}</div>
          <div class="kv-key">Erstattet</div><div class="kv-val amount-pos">${escapeHtml(formatMoney(s.reimbursed_total || 0, "EUR"))}</div>
          <div class="kv-key">Eigenanteil</div><div class="kv-val amount-neg">${escapeHtml(formatMoney(s.own_share_total || 0, "EUR"))}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Quellordner (read-only)</h3>
        <div class="readonly-link-box">
          <div class="readonly-link-label">Pfad</div>
          <div class="readonly-link-path">${escapeHtml(uv.source_root || "–")}</div>
        </div>
      </div>
    `;
  }

  // ---------- uniVersa Vertrag (Stammdaten) ----------

  async function loadContractView() {
    try {
      const data = await shell().apiJson("/api/versicherungen/contract?provider=universa");
      insState.contractPayload = data;
      populateContractForm(data.contract_info || {});
      renderContractDetails(data);
    } catch (err) {
      els.contractDetailsBody.innerHTML = `<div class="empty-state">Fehler beim Laden: ${shell().escapeHtml(err.message)}</div>`;
    }
  }

  function populateContractForm(ci) {
    els.contractPolicyNumber.value = ci.policy_number || "";
    els.contractPolicyholder.value = ci.policyholder || "";
    els.contractTariff.value = ci.tariff || "";
    els.contractStart.value = ci.contract_start || "";
    els.contractMonthly.value = ci.monthly_contribution ?? "";
    els.contractSubsidy.value = ci.employer_subsidy ?? "";
    els.contractDeductible.value = ci.deductible ?? "";
    els.contractInterval.value = ci.payment_interval || "monthly";
    els.contractContact.value = ci.contact || "";
    els.contractNotes.value = ci.notes || "";
    els.contractSaveFeedback.textContent = "";
    if (ci.updated_at) {
      els.contractSubtitle.textContent = `Zuletzt gespeichert: ${shell().formatDateTime(ci.updated_at)}`;
    } else {
      els.contractSubtitle.textContent = "Vertragsstammdaten (Versicherungsnr., Tarif, Beitrag)";
    }
  }

  function renderContractDetails(data) {
    const { escapeHtml, formatMoney, formatDate } = shell();
    const ci = data.contract_info || {};
    const drv = data.derived || {};
    const monthly = ci.monthly_contribution ?? drv.latest_monthly_contribution;
    const subsidy = ci.employer_subsidy ?? drv.latest_employer_subsidy;
    const annual = monthly !== null && monthly !== undefined ? Number(monthly) * 12 : null;
    const ownMonthly =
      monthly !== null && monthly !== undefined && subsidy !== null && subsidy !== undefined
        ? Number(monthly) - Number(subsidy)
        : null;

    const recentDocs = drv.recent_documents || [];
    const docsHtml = recentDocs.length
      ? `<div class="derived-doc-list">${recentDocs
          .map(
            (d) => `
              <button type="button" class="derived-doc-btn" data-open-ver-doc="${escapeHtml(d.doc_id)}">
                <span><strong>${escapeHtml(d.title)}</strong> <span class="subtitle" style="display:inline;">(${escapeHtml(formatDate(d.doc_date))})</span></span>
                <span class="pill pill-muted">${escapeHtml(SUBTYPE_LABELS[d.doc_subtype] || "Vertrags-Info")}</span>
              </button>
            `
          )
          .join("")}</div>`
      : `<div class="subtitle">Noch keine Vertragsdokumente erfasst.</div>`;

    els.contractDetailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount">${monthly !== null && monthly !== undefined ? `${escapeHtml(formatMoney(monthly, "EUR"))}/Mt.` : "–"}</div>
          <div class="detail-counterparty-title">${escapeHtml(ci.tariff || drv.latest_tariff || "uniVersa Krankenversicherung")}</div>
          <div class="subtitle">Vers.-Nr.: ${escapeHtml(ci.policy_number || drv.latest_policy_number || "noch nicht hinterlegt")} · ${escapeHtml(INTERVAL_LABELS[ci.payment_interval] || "Monatlich")}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Beitragsübersicht</h3>
        <div class="kv-grid">
          <div class="kv-key">Monatsbeitrag</div><div class="kv-val">${monthly !== null && monthly !== undefined ? escapeHtml(formatMoney(monthly, "EUR")) : "–"}</div>
          <div class="kv-key">AG-Zuschuss</div><div class="kv-val amount-pos">${subsidy !== null && subsidy !== undefined ? escapeHtml(formatMoney(subsidy, "EUR")) : "–"}</div>
          <div class="kv-key">Netto-Eigenanteil</div><div class="kv-val"><strong>${ownMonthly !== null ? escapeHtml(formatMoney(ownMonthly, "EUR")) : "–"}</strong></div>
          <div class="kv-key">Jahresbeitrag</div><div class="kv-val">${annual !== null ? escapeHtml(formatMoney(annual, "EUR")) : "–"}</div>
          <div class="kv-key">Selbstbeteiligung</div><div class="kv-val">${ci.deductible !== null && ci.deductible !== undefined ? escapeHtml(formatMoney(ci.deductible, "EUR")) : "–"}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Aus Vertragsdokumenten erkannt (${drv.document_count ?? 0})</h3>
        <div class="kv-grid">
          <div class="kv-key">Versicherungsnr.</div><div class="kv-val mono">${escapeHtml(drv.latest_policy_number || "–")}</div>
          <div class="kv-key">Tarif</div><div class="kv-val">${escapeHtml(drv.latest_tariff || "–")}</div>
          <div class="kv-key">Akt. Beitrag</div><div class="kv-val">${drv.latest_monthly_contribution !== null && drv.latest_monthly_contribution !== undefined ? escapeHtml(formatMoney(drv.latest_monthly_contribution, "EUR")) : "–"}</div>
          <div class="kv-key">Gültig ab</div><div class="kv-val">${escapeHtml(formatDate(drv.latest_effective_from))}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Verknüpfte Vertrags-Infos</h3>
        ${docsHtml}
      </div>
    `;

    els.contractDetailsBody.querySelectorAll("[data-open-ver-doc]").forEach((btn) => {
      btn.addEventListener("click", () => {
        openCategory("universa", "vertragsdokument", btn.getAttribute("data-open-ver-doc"));
      });
    });
  }

  async function saveContractForm(e) {
    e.preventDefault();
    const payload = {
      provider: "universa",
      policy_number: els.contractPolicyNumber.value.trim() || null,
      policyholder: els.contractPolicyholder.value.trim() || null,
      tariff: els.contractTariff.value.trim() || null,
      contract_start: els.contractStart.value || null,
      monthly_contribution: els.contractMonthly.value !== "" ? Number(els.contractMonthly.value) : null,
      employer_subsidy: els.contractSubsidy.value !== "" ? Number(els.contractSubsidy.value) : null,
      deductible: els.contractDeductible.value !== "" ? Number(els.contractDeductible.value) : null,
      payment_interval: els.contractInterval.value || "monthly",
      contact: els.contractContact.value.trim() || null,
      notes: els.contractNotes.value.trim() || null,
      currency: "EUR",
    };

    try {
      await shell().apiJson("/api/versicherungen/contract", {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      els.contractSaveFeedback.textContent = "Gespeichert ✓";
      await loadProviders();
      await loadContractView();
      await shell().loadStatus();
    } catch (err) {
      els.contractSaveFeedback.textContent = `Fehler: ${err.message}`;
    }
  }

  function applyDerivedContractValues() {
    const drv = insState.contractPayload && insState.contractPayload.derived;
    if (!drv) return;
    if (drv.latest_policy_number) els.contractPolicyNumber.value = drv.latest_policy_number;
    if (drv.latest_tariff) els.contractTariff.value = drv.latest_tariff;
    if (drv.latest_monthly_contribution !== null && drv.latest_monthly_contribution !== undefined) {
      els.contractMonthly.value = drv.latest_monthly_contribution;
    }
    if (drv.latest_employer_subsidy !== null && drv.latest_employer_subsidy !== undefined) {
      els.contractSubsidy.value = drv.latest_employer_subsidy;
    }
    els.contractSaveFeedback.textContent = "Werte übernommen – noch nicht gespeichert";
  }

  // ---------- Docs: Abrechnungen & Vertrags-Infos ----------

  function resetDocSplitView() {
    els.metaForm.hidden = true;
    els.metaEmpty.hidden = false;
    els.detailTitle.textContent = "Versicherungsdokument & Vorschau";
    els.detailPath.textContent = "Kein Dokument ausgewählt";
    els.openExternal.hidden = true;
    els.openExternal.href = "#";
    els.saveFeedback.textContent = "";
    els.pdfFrame.hidden = true;
    els.pdfFrame.src = "about:blank";
    els.imgPreview.hidden = true;
    els.imgPreview.removeAttribute("src");
    els.pdfEmpty.hidden = false;
    els.pdfEmpty.textContent = "PDF- / Dokument-Vorschau erscheint hier.";
  }

  function openCategory(provider, category, preselectDocId = null) {
    insState.provider = provider || "universa";
    insState.category = category || "abrechnung";
    insState.selectedDocId = preselectDocId || null;
    resetDocSplitView();
    updateCategoryChrome();
    shell().switchView("versicherungen");
    updateCategoryNav();
  }

  function updateCategoryNav() {
    shell().clearAllNavActive();
    els.navCatBtns().forEach((btn) => {
      const active =
        btn.getAttribute("data-ins-provider") === insState.provider &&
        btn.getAttribute("data-ins-category") === insState.category;
      btn.classList.toggle("active", active);
    });
  }

  function updateCategoryChrome() {
    const isAbr = insState.category === "abrechnung";
    els.viewTitle.textContent = isAbr
      ? "uniVersa · Abrechnungen"
      : "uniVersa · Vertrags-Infos";

    const prevStatus = els.filterStatus.value;
    if (isAbr) {
      els.filterStatus.innerHTML = `
        <option value="">Alle Status</option>
        <option value="open">Offen / Eingereicht</option>
        <option value="reimbursed">Erstattet</option>
        <option value="partial">Teilerstattet</option>
        <option value="deductible">Selbstbeteiligung</option>
        <option value="rejected">Abgelehnt</option>
        <option value="unknown">Unbekannt</option>
      `;
    } else {
      els.filterStatus.innerHTML = `
        <option value="">Alle Untertypen</option>
        <option value="beitragsanpassung">Beitragsanpassung</option>
        <option value="police">Police / Versicherungsschein</option>
        <option value="nachtrag">Nachtrag</option>
        <option value="steuerbescheinigung">Steuerbescheinigung</option>
        <option value="sonstiges">Sonstiges</option>
      `;
    }
    if (Array.from(els.filterStatus.options).some((o) => o.value === prevStatus)) {
      els.filterStatus.value = prevStatus;
    }
  }

  function toggleCategorySections(category) {
    const isContract = category === "vertragsdokument";
    els.sectionSettlement.hidden = isContract;
    els.sectionContract.hidden = !isContract;
  }

  async function loadConfig() {
    try {
      insState.config = await shell().apiJson(`/api/versicherungen/config?provider=${encodeURIComponent(insState.provider)}`);
      const existsHint = insState.config.exists ? "" : " (Ordner noch nicht vorhanden)";
      const subtitleText = `Quelle (read-only): ${insState.config.source_root}${existsHint}`;
      els.viewSubtitle.textContent = subtitleText;
      els.viewSubtitle.title = subtitleText;
    } catch (err) {
      els.viewSubtitle.textContent = `Konfiguration nicht lesbar: ${err.message}`;
    }
  }

  async function loadDocuments() {
    const params = new URLSearchParams();
    params.set("provider", insState.provider);
    params.set("category", insState.category);
    const q = els.filterQuery.value.trim();
    const st = els.filterStatus.value;
    if (q) params.set("q", q);
    if (st) params.set("status", st);
    if (els.filterReview.checked) params.set("needs_review", "true");

    try {
      const data = await shell().apiJson(`/api/versicherungen/documents?${params.toString()}`);
      insState.documents = data.documents || [];
      renderSummary(data);
      renderDocList();
      if (insState.selectedDocId && insState.documents.some((d) => d.doc_id === insState.selectedDocId)) {
        await selectDocument(insState.selectedDocId);
      }
      await loadProviders();
    } catch (err) {
      els.docList.innerHTML = `<div class="empty-state">Fehler: ${shell().escapeHtml(err.message)}</div>`;
    }
  }

  function renderSummary(data) {
    const { formatMoney } = shell();
    const s = data.summary || {};
    const count = data.total ?? insState.documents.length;

    if (insState.category === "abrechnung") {
      els.sumLabel1.textContent = "Abrechnungen";
      els.sumVal1.textContent = String(count);
      els.sumLabel2.textContent = "Eingereicht";
      els.sumVal2.textContent = formatMoney(s.submitted_total || 0, "EUR");
      els.sumLabel3.textContent = "Erstattet";
      els.sumVal3.textContent = formatMoney(s.reimbursed_total || 0, "EUR");
      els.sumItem4.hidden = false;
      els.sumItem4.parentElement.classList.remove("summary-bar-3");
      els.sumLabel4.textContent = "Eigenanteil";
      els.sumVal4.textContent = formatMoney(s.own_share_total || 0, "EUR");
    } else {
      els.sumLabel1.textContent = "Dokumente";
      els.sumVal1.textContent = String(count);
      els.sumLabel2.textContent = "Akt. Monatsbeitrag";
      els.sumVal2.textContent =
        s.latest_monthly_contribution !== null && s.latest_monthly_contribution !== undefined
          ? formatMoney(s.latest_monthly_contribution, "EUR")
          : "–";
      els.sumLabel3.textContent = "Jahresbeitrag";
      els.sumVal3.textContent =
        s.annual_contribution !== null && s.annual_contribution !== undefined
          ? formatMoney(s.annual_contribution, "EUR")
          : "–";
      els.sumItem4.hidden = true;
      els.sumItem4.parentElement.classList.add("summary-bar-3");
    }
  }

  function renderDocList() {
    const { escapeHtml, formatDate, formatMoney } = shell();
    if (!insState.documents.length) {
      els.docList.innerHTML = `<div class="empty-state">Keine Dokumente in dieser Kategorie. Klicke auf „↻ Scannen“ oder nutze „uniVersa → Portal / Upload“.</div>`;
      return;
    }

    els.docList.innerHTML = insState.documents
      .map((doc) => {
        const active = doc.doc_id === insState.selectedDocId ? "selected" : "";
        let amountHtml = "";
        let metaBadge = "";
        if (doc.category === "abrechnung") {
          const s = doc.settlement || {};
          if (s.reimbursed_amount !== null && s.reimbursed_amount !== undefined) {
            amountHtml = `<div class="txn-amount amount-pos">${formatMoney(s.reimbursed_amount, s.currency || "EUR")}</div>`;
          }
          const lbl = SETTLEMENT_STATUS_LABELS[s.status] || "Abrechnung";
          const posCount = Array.isArray(s.positions) ? s.positions.length : 0;
          const posBadge = posCount > 0 ? ` <span class="pill pill-muted">${posCount} Pos.</span>` : "";
          metaBadge = `<span class="pill pill-muted">${escapeHtml(lbl)}</span>${posBadge}`;
        } else {
          const c = doc.contract || {};
          if (c.monthly_contribution !== null && c.monthly_contribution !== undefined) {
            amountHtml = `<div class="txn-amount">${formatMoney(c.monthly_contribution, c.currency || "EUR")}/Mt.</div>`;
          }
          const lbl = SUBTYPE_LABELS[doc.doc_subtype] || "Vertrags-Info";
          metaBadge = `<span class="pill pill-muted">${escapeHtml(lbl)}</span>`;
        }
        const reviewBadge = doc.needs_review ? `<span class="pill pill-warn">Prüfen</span>` : "";
        return `
          <div class="txn-row ${active}" role="option" data-ins-doc-id="${escapeHtml(doc.doc_id)}">
            <div class="txn-date">${escapeHtml(formatDate(doc.doc_date))}</div>
            <div class="txn-main">
              <div class="txn-counterparty">${escapeHtml(doc.title || doc.filename)}</div>
              <div class="txn-purpose">${escapeHtml(doc.source_relpath || doc.filename)}</div>
              <div class="doc-item-badges">${metaBadge} ${reviewBadge}</div>
            </div>
            <div class="txn-right">${amountHtml}</div>
          </div>
        `;
      })
      .join("");

    els.docList.querySelectorAll("[data-ins-doc-id]").forEach((row) => {
      row.addEventListener("click", () => selectDocument(row.getAttribute("data-ins-doc-id")));
    });
  }

  async function selectDocument(docId) {
    insState.selectedDocId = docId;
    els.docList.querySelectorAll("[data-ins-doc-id]").forEach((r) => {
      r.classList.toggle("selected", r.getAttribute("data-ins-doc-id") === docId);
    });

    try {
      const resp = await shell().apiJson(`/api/versicherungen/documents/${encodeURIComponent(docId)}`);
      populateForm(resp.document, resp.file_exists);
    } catch (err) {
      els.saveFeedback.textContent = `Fehler: ${err.message}`;
    }
  }

  function renderSettlementPositions(s) {
    const box = els.settlementPositionsBox;
    if (!box) return;
    const positions = Array.isArray(s && s.positions) ? s.positions : [];
    const docAnns = Array.isArray(s && s.annotations) ? s.annotations : [];
    const flags = Array.isArray(s && s.rule_flags) ? s.rule_flags : [];
    if (!positions.length && !docAnns.length && !flags.length) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }

    const { escapeHtml, formatMoney } = shell();
    const cur = (s && s.currency) || "EUR";
    const badgesHtml = flags
      .map((f) => {
        const isWarn = ["goae_correction", "exclusion_or_correction", "duplicate", "bre_deferred", "offset_applied", "reconciliation_mismatch"].includes(f);
        return `<span class="pill ${isWarn ? "pill-warn" : "pill-muted"}">${escapeHtml(RULE_FLAG_LABELS[f] || f)}</span>`;
      })
      .join("");
    const recBadge = s && s.reconciled === true ? `<span class="pill pill-ok">Summen OK ✓</span>` : "";

    const metaParts = [];
    if (s.payout_amount !== null && s.payout_amount !== undefined) {
      metaParts.push(`<span>Auszahlung: <strong>${escapeHtml(formatMoney(s.payout_amount, cur))}</strong></span>`);
    }
    if (s.offset_amount) {
      metaParts.push(`<span>Verrechnung: <strong>-${escapeHtml(formatMoney(s.offset_amount, cur))}</strong></span>`);
    }
    if (s.deductible_amount) {
      metaParts.push(`<span>Selbstbeteiligung: <strong>${escapeHtml(formatMoney(s.deductible_amount, cur))}</strong></span>`);
    }
    if (Array.isArray(s.payout_recipients) && s.payout_recipients.length) {
      const names = s.payout_recipients.map((r) => r.recipient || r.iban).filter(Boolean).join(", ");
      if (names) metaParts.push(`<span>Empfänger: <strong>${escapeHtml(names)}</strong></span>`);
    }

    const posHtml = positions
      .map((p) => {
        const amtParts = [];
        if (p.invoice_amount !== null && p.invoice_amount !== undefined) {
          amtParts.push(`Rechnung: <strong>${escapeHtml(formatMoney(p.invoice_amount, cur))}</strong>`);
        } else if (p.invoice_share !== null && p.invoice_share !== undefined) {
          amtParts.push(`Anteil: <strong>${escapeHtml(formatMoney(p.invoice_share, cur))}</strong>`);
        }
        if (p.corrected_amount) amtParts.push(`Korr.: ${escapeHtml(formatMoney(p.corrected_amount, cur))}`);
        if (p.deferred_amount) amtParts.push(`Zurückgest.: ${escapeHtml(formatMoney(p.deferred_amount, cur))}`);
        if (p.tariff_own_share) amtParts.push(`Eigenant.: ${escapeHtml(formatMoney(p.tariff_own_share, cur))}`);
        if (p.deductible_amount) amtParts.push(`SB: ${escapeHtml(formatMoney(p.deductible_amount, cur))}`);
        if (p.reimbursed_amount !== null && p.reimbursed_amount !== undefined) {
          amtParts.push(`Erstattung: <strong class="amount-pos">${escapeHtml(formatMoney(p.reimbursed_amount, cur))}</strong>`);
        }

        const pAnns = Array.isArray(p.annotations) ? p.annotations : [];
        const notesHtml = pAnns.length
          ? `<div class="ins-pos-notes">${pAnns
              .map((a) => {
                const prefix = [a.code ? `[${a.code}]` : "", a.title || ""].filter(Boolean).join(" ");
                return `<div class="ins-pos-note">${prefix ? `<strong>${escapeHtml(prefix)}:</strong> ` : ""}${escapeHtml(a.text || "")}</div>`;
              })
              .join("")}</div>`
          : "";

        return `
          <div class="ins-pos-card ${p.is_cancellation ? "ins-pos-cancel" : ""}">
            <div class="ins-pos-head">
              <span class="ins-pos-title">${escapeHtml(p.receipt_number || "–")} · ${escapeHtml(p.description || "Position")}</span>
              <span class="ins-pos-sub">${escapeHtml(p.treatment_period || "")}${p.tariff ? ` · ${escapeHtml(p.tariff)}` : ""}</span>
            </div>
            <div class="ins-pos-amounts">${amtParts.join(" · ")}</div>
            ${notesHtml}
          </div>
        `;
      })
      .join("");

    const docAnnsHtml = docAnns.length
      ? `<div class="ins-pos-notes">${docAnns
          .map((a) => {
            let extra = "";
            if (a.type === "bre" && a.expected_bre !== undefined) {
              extra = ` (Erstattung: ${formatMoney(a.possible_reimbursement || 0, cur)} vs. BRE: ${formatMoney(a.expected_bre, cur)})`;
            }
            return `<div class="ins-pos-note"><strong>Hinweis (${escapeHtml(a.type || "Info")}):</strong> ${escapeHtml((a.text || "") + extra)}</div>`;
          })
          .join("")}</div>`
      : "";

    box.innerHTML = `
      <div class="form-section-title" style="margin:0;">Positionen (${positions.length}) &amp; Regeln (uniVersa 2026+)</div>
      ${badgesHtml || recBadge ? `<div class="ins-rule-badges">${recBadge}${badgesHtml}</div>` : ""}
      ${metaParts.length ? `<div class="ins-pos-meta-row">${metaParts.join("")}</div>` : ""}
      <div class="ins-pos-list">${posHtml}</div>
      ${docAnnsHtml}
    `;
    box.hidden = false;
  }

  function populateForm(doc, fileExists) {
    els.metaEmpty.hidden = true;
    els.metaForm.hidden = false;
    els.saveFeedback.textContent = "";

    els.detailTitle.textContent = doc.title || doc.filename || "Versicherungsdokument";
    els.detailPath.textContent = doc.source_relpath || doc.source_path || "";

    els.editId.value = doc.doc_id || "";
    els.editCategory.value = doc.category || "";
    els.editDate.value = doc.doc_date || "";
    els.editTitle.value = doc.title || "";
    els.editNotes.value = doc.notes || "";
    els.editNeedsReview.checked = Boolean(doc.needs_review);
    els.editSourcePath.textContent = doc.source_path || "–";

    const s = doc.settlement || {};
    els.editSNumber.value = s.settlement_number || "";
    els.editSStatus.value = s.status || "unknown";
    els.editSSubmitted.value = s.submitted_amount ?? "";
    els.editSReimbursed.value = s.reimbursed_amount ?? "";
    els.editSOwnShare.value = s.own_share ?? "";
    els.editSAerzteId.value = s.aerzte_doc_id || "";
    els.editSTxnId.value = s.transaction_id || "";
    renderSettlementPositions(s);

    const c = doc.contract || {};
    els.editSubtype.value = doc.doc_subtype || "";
    els.editCEffective.value = c.effective_from || "";
    els.editCPolicy.value = c.policy_number || "";
    els.editCTariff.value = c.tariff || "";
    els.editCMonthly.value = c.monthly_contribution ?? "";
    els.editCSubsidy.value = c.employer_subsidy ?? "";

    toggleCategorySections(doc.category || insState.category);

    const fileUrl = `/api/versicherungen/documents/${encodeURIComponent(doc.doc_id)}/file`;
    els.openExternal.href = fileUrl;
    els.openExternal.hidden = !fileExists;

    const ext = String(doc.file_extension || "").toLowerCase();
    els.pdfFrame.hidden = true;
    els.imgPreview.hidden = true;
    els.pdfEmpty.hidden = false;

    if (!fileExists) {
      els.pdfEmpty.textContent = `Originaldatei nicht gefunden: ${doc.source_path}`;
    } else if (ext === ".pdf") {
      els.pdfEmpty.hidden = true;
      els.pdfFrame.src = fileUrl;
      els.pdfFrame.hidden = false;
    } else if ([".png", ".jpg", ".jpeg", ".tif", ".tiff"].includes(ext)) {
      els.pdfEmpty.hidden = true;
      els.imgPreview.src = fileUrl;
      els.imgPreview.hidden = false;
    } else {
      els.pdfEmpty.textContent = `Keine Inline-Vorschau für ${ext}. Nutze „↗ Original öffnen“.`;
    }
  }

  async function saveMetadata(e) {
    e.preventDefault();
    const docId = els.editId.value;
    if (!docId) return;

    const cat = els.editCategory.value || null;
    const payload = {
      category: cat,
      doc_date: els.editDate.value || null,
      title: els.editTitle.value.trim() || null,
      notes: els.editNotes.value.trim() || null,
      needs_review: els.editNeedsReview.checked,
    };

    if (cat === "vertragsdokument") {
      payload.doc_subtype = els.editSubtype.value || null;
      payload.contract = {
        policy_number: els.editCPolicy.value.trim() || null,
        tariff: els.editCTariff.value.trim() || null,
        effective_from: els.editCEffective.value || null,
        monthly_contribution: els.editCMonthly.value !== "" ? Number(els.editCMonthly.value) : null,
        employer_subsidy: els.editCSubsidy.value !== "" ? Number(els.editCSubsidy.value) : null,
        currency: "EUR",
      };
    } else {
      payload.settlement = {
        settlement_number: els.editSNumber.value.trim() || null,
        status: els.editSStatus.value || "unknown",
        submitted_amount: els.editSSubmitted.value !== "" ? Number(els.editSSubmitted.value) : null,
        reimbursed_amount: els.editSReimbursed.value !== "" ? Number(els.editSReimbursed.value) : null,
        own_share: els.editSOwnShare.value !== "" ? Number(els.editSOwnShare.value) : null,
        aerzte_doc_id: els.editSAerzteId.value.trim() || null,
        transaction_id: els.editSTxnId.value.trim() || null,
        currency: "EUR",
      };
    }

    try {
      const resp = await shell().apiJson(`/api/versicherungen/documents/${encodeURIComponent(docId)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      els.saveFeedback.textContent = "Gespeichert ✓";
      populateForm(resp.document, true);
      await loadDocuments();
      await shell().loadStatus();
    } catch (err) {
      els.saveFeedback.textContent = `Fehler: ${err.message}`;
    }
  }

  async function triggerScan() {
    shell().setStatus("working", "Scanne uniVersa-Ordner (read-only) …");
    try {
      const res = await shell().apiJson("/api/versicherungen/scan", {
        method: "POST",
        body: JSON.stringify({ provider: insState.provider, dry_run: false }),
      });
      shell().setStatus(
        "ready",
        `uniVersa-Scan OK: ${res.inserted} neu · ${res.updated} aktualisiert · ${res.unchanged} unverändert`
      );
      await loadProviders();
      renderUniversaOverview();
      renderProvidersList();
      await loadConfig();
      await loadDocuments();
      await shell().loadStatus();
    } catch (err) {
      shell().setStatus("error", `uniVersa-Scan fehlgeschlagen: ${err.message}`);
    }
  }

  // ---------- Import uniVersa (Portal Live-Browser + Upload) ----------

  function renderImportState(st) {
    if (!st) return;
    insState.importState = st;
    if (st.viewport) insState.viewport = st.viewport;

    const statusLabels = {
      idle: "Bereit",
      starting: "Startet …",
      browsing: "Portal aktiv",
      scanning: "Scanne …",
      done: "Fertig",
      error: "Fehler",
    };
    const label = statusLabels[st.status] || st.status;
    els.impStatusPill.textContent = label;
    els.instructionText.textContent = st.instruction || "";
    if (st.current_url) els.browserUrlBar.value = st.current_url;
    if (st.target_category !== undefined && els.portalCategory.value !== st.target_category) {
      els.portalCategory.value = st.target_category;
    }

    const open = Boolean(st.browser_open);
    els.btnStart.hidden = open;
    els.btnImpScan.hidden = !open;
    els.btnClose.hidden = !open;
    els.btnCancel.hidden = !open && st.status !== "starting";
    els.browserPlaceholder.hidden = open;

    const dls = st.downloaded_files || [];
    els.downloadsCard.hidden = dls.length === 0;
    els.downloadsCount.textContent = String(dls.length);
    els.downloadsList.innerHTML = dls
      .map((d) => `<li><strong>${shell().escapeHtml(d.filename)}</strong> (${shell().escapeHtml(d.saved_at)})</li>`)
      .join("");

    const steps = st.steps || [];
    els.stepList.innerHTML = steps
      .map((step) => {
        const cls = step.index < st.step_index ? "done" : step.index === st.step_index ? "active" : "";
        return `<li class="${cls}"><strong>${shell().escapeHtml(step.title)}</strong><div>${shell().escapeHtml(step.description)}</div></li>`;
      })
      .join("");

    const logs = st.logs || [];
    els.logBox.innerHTML = logs.length
      ? logs
          .map(
            (l) =>
              `<div class="log-line"><span class="log-time">${shell().escapeHtml(l.time)}</span> ${shell().escapeHtml(l.text)}</div>`
          )
          .join("")
      : `<div class="log-empty">Noch keine Einträge.</div>`;
    els.logBox.scrollTop = els.logBox.scrollHeight;
  }

  async function loadImportState() {
    try {
      const st = await shell().apiJson("/api/import/universa/state");
      renderImportState(st);
    } catch {
      // ignore
    }
  }

  function connectBrowserWebSocket() {
    if (insState.ws && (insState.ws.readyState === WebSocket.OPEN || insState.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/import/universa`);
    insState.ws = ws;

    ws.onopen = () => {
      els.browserConnPill.textContent = "Verbunden";
      els.browserConnPill.classList.remove("pill-muted");
    };
    ws.onclose = () => {
      els.browserConnPill.textContent = "Getrennt";
      els.browserConnPill.classList.add("pill-muted");
      insState.ws = null;
    };
    ws.onmessage = (event) => {
      let msg;
      try {
        msg = JSON.parse(event.data);
      } catch {
        return;
      }
      if (msg.type === "state" && msg.state) {
        renderImportState(msg.state);
      } else if (msg.type === "frame" && msg.data) {
        const img = new Image();
        img.onload = () => {
          const ctx = els.browserCanvas.getContext("2d");
          if (ctx) ctx.drawImage(img, 0, 0, els.browserCanvas.width, els.browserCanvas.height);
        };
        img.src = `data:image/jpeg;base64,${msg.data}`;
      }
    };
  }

  function sendWs(payload) {
    if (insState.ws && insState.ws.readyState === WebSocket.OPEN) {
      insState.ws.send(JSON.stringify(payload));
    }
  }

  function initBrowserInput() {
    const canvas = els.browserCanvas;
    if (!canvas) return;
    let lastMove = 0;
    const coords = (e) => {
      const rect = canvas.getBoundingClientRect();
      return {
        x: ((e.clientX - rect.left) / rect.width) * insState.viewport.width,
        y: ((e.clientY - rect.top) / rect.height) * insState.viewport.height,
      };
    };
    canvas.addEventListener("mousedown", (e) => {
      canvas.focus();
      const { x, y } = coords(e);
      sendWs({ type: "mouse_down", x, y, button: e.button === 2 ? "right" : "left", clickCount: e.detail || 1 });
    });
    canvas.addEventListener("mouseup", (e) => {
      const { x, y } = coords(e);
      sendWs({ type: "mouse_up", x, y, button: e.button === 2 ? "right" : "left", clickCount: e.detail || 1 });
    });
    canvas.addEventListener("mousemove", (e) => {
      const now = performance.now();
      if (now - lastMove < 40) return;
      lastMove = now;
      const { x, y } = coords(e);
      sendWs({ type: "mouse_move", x, y });
    });
    canvas.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const { x, y } = coords(e);
        sendWs({ type: "wheel", x, y, deltaX: e.deltaX, deltaY: e.deltaY });
      },
      { passive: false }
    );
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
    els.btnBrowserBack.addEventListener("click", () => sendWs({ type: "go_back" }));
    els.btnBrowserReload.addEventListener("click", () => sendWs({ type: "reload" }));
  }

  async function uploadSelectedFiles() {
    const files = Array.from(els.uploadFiles.files || []);
    if (!files.length) {
      els.uploadFeedback.textContent = "Bitte mindestens eine Datei auswählen.";
      return;
    }
    const targetCat = els.uploadCategory.value || null;
    els.uploadFeedback.textContent = `Importiere ${files.length} Datei(en) …`;
    let okCount = 0;
    for (let i = 0; i < files.length; i++) {
      const file = files[i];
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let bin = "";
      for (let j = 0; j < bytes.length; j++) bin += String.fromCharCode(bytes[j]);
      await shell().apiJson("/api/versicherungen/upload", {
        method: "POST",
        body: JSON.stringify({
          provider: insState.provider,
          target_category: targetCat,
          filename: file.name,
          content_base64: btoa(bin),
          auto_scan: i === files.length - 1,
        }),
      });
      okCount += 1;
    }
    els.uploadFiles.value = "";
    els.uploadFeedback.textContent = `${okCount} Datei(en) gespeichert und gescannt ✓`;
    await loadProviders();
    await shell().loadStatus();
  }

  function initSplitDrag() {
    const handle = els.splitHandle;
    if (!handle || !els.splitContainer || !els.metaPane) return;

    const storageKey = "versicherungen.metaSplitPct";
    const applySplitPct = (pct) => {
      const clamped = Math.max(15, Math.min(85, pct));
      const val = `${clamped.toFixed(2)}%`;
      els.metaPane.style.flexBasis = val;
      els.metaPane.style.width = val;
    };

    const savedPct = parseFloat(localStorage.getItem(storageKey));
    if (Number.isFinite(savedPct)) {
      applySplitPct(savedPct);
    }

    handle.addEventListener("dblclick", () => {
      applySplitPct(50);
      localStorage.removeItem(storageKey);
    });

    handle.addEventListener("mousedown", (e) => {
      e.preventDefault();
      handle.classList.add("dragging");
      document.body.classList.add("resizing-col");
      if (els.pdfFrame) els.pdfFrame.style.pointerEvents = "none";

      const onMove = (ev) => {
        const rect = els.splitContainer.getBoundingClientRect();
        if (rect.width <= 0) return;
        const minPx = 240;
        const maxPx = Math.max(minPx, rect.width - 180);
        const width = Math.max(minPx, Math.min(maxPx, ev.clientX - rect.left));
        const pct = (width / rect.width) * 100;
        applySplitPct(pct);
        localStorage.setItem(storageKey, pct.toFixed(2));
      };
      const onUp = () => {
        handle.classList.remove("dragging");
        document.body.classList.remove("resizing-col");
        if (els.pdfFrame) els.pdfFrame.style.pointerEvents = "";
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    });
  }

  async function openConfigModal() {
    await loadConfig();
    els.cfgSourceRoot.value = insState.config?.source_root || "";
    els.cfgModal.hidden = false;
  }

  function init() {
    els.navCatBtns().forEach((btn) => {
      btn.addEventListener("click", () => {
        openCategory(
          btn.getAttribute("data-ins-provider") || "universa",
          btn.getAttribute("data-ins-category") || "abrechnung"
        );
      });
    });

    // Overview quick actions
    const goImport = () => shell().switchView("import-universa");
    if (els.btnUniversaQuickImport) els.btnUniversaQuickImport.addEventListener("click", goImport);
    if (els.btnUniversaCardImport) els.btnUniversaCardImport.addEventListener("click", goImport);
    if (els.btnUniversaQuickScan) els.btnUniversaQuickScan.addEventListener("click", triggerScan);
    if (els.btnUniversaCardScan) els.btnUniversaCardScan.addEventListener("click", triggerScan);
    if (els.btnUniversaQuickConfig) els.btnUniversaQuickConfig.addEventListener("click", openConfigModal);
    if (els.btnImportUniversaBack) {
      els.btnImportUniversaBack.addEventListener("click", () => shell().switchView("ins-universa"));
    }

    // Vertrag form
    if (els.contractForm) els.contractForm.addEventListener("submit", saveContractForm);
    if (els.btnContractApplyDerived) els.btnContractApplyDerived.addEventListener("click", applyDerivedContractValues);

    els.editCategory.addEventListener("change", () => toggleCategorySections(els.editCategory.value));
    els.metaForm.addEventListener("submit", saveMetadata);
    els.btnScan.addEventListener("click", triggerScan);

    const scheduleFilter = () => {
      clearTimeout(insState.filterTimer);
      insState.filterTimer = setTimeout(loadDocuments, 180);
    };
    els.filterQuery.addEventListener("input", scheduleFilter);
    els.filterStatus.addEventListener("change", loadDocuments);
    els.filterReview.addEventListener("change", loadDocuments);
    els.btnFilterReset.addEventListener("click", () => {
      els.filterQuery.value = "";
      els.filterStatus.value = "";
      els.filterReview.checked = false;
      loadDocuments();
    });

    const closeCfg = () => {
      els.cfgModal.hidden = true;
    };
    els.btnConfig.addEventListener("click", openConfigModal);
    els.btnCfgClose.addEventListener("click", closeCfg);
    els.btnCfgCancel.addEventListener("click", closeCfg);
    els.cfgForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      await shell().apiJson("/api/versicherungen/config", {
        method: "PUT",
        body: JSON.stringify({ provider: insState.provider, source_root: els.cfgSourceRoot.value.trim() }),
      });
      closeCfg();
      await triggerScan();
    });

    // Import uniVersa controls
    const startPortal = async () => {
      connectBrowserWebSocket();
      const st = await shell().apiJson("/api/import/universa/start", {
        method: "POST",
        body: JSON.stringify({
          external_window: els.optExternal.checked,
          target_category: els.portalCategory.value,
        }),
      });
      renderImportState(st);
    };
    els.btnStart.addEventListener("click", startPortal);
    els.btnPlaceholderStart.addEventListener("click", startPortal);
    els.portalCategory.addEventListener("change", async () => {
      const st = await shell().apiJson("/api/import/universa/category", {
        method: "PUT",
        body: JSON.stringify({ target_category: els.portalCategory.value }),
      });
      renderImportState(st);
    });
    els.btnImpScan.addEventListener("click", async () => {
      const st = await shell().apiJson("/api/import/universa/scan", { method: "POST" });
      renderImportState(st);
      await loadProviders();
      await shell().loadStatus();
    });
    els.btnClose.addEventListener("click", async () => {
      const st = await shell().apiJson("/api/import/universa/close", { method: "POST" });
      renderImportState(st);
      await loadProviders();
      await shell().loadStatus();
    });
    els.btnCancel.addEventListener("click", async () => {
      const st = await shell().apiJson("/api/import/universa/cancel", { method: "POST" });
      renderImportState(st);
    });
    els.btnUpload.addEventListener("click", () => {
      uploadSelectedFiles().catch((err) => {
        els.uploadFeedback.textContent = `Fehler: ${err.message}`;
      });
    });
    els.btnDirectScan.addEventListener("click", triggerScan);

    initSplitDrag();
    initBrowserInput();
    loadProviders();
  }

  window.HomeOfficeInsurance = {
    setGroupFilter(group) {
      insState.groupFilter = group || null;
    },
    async onActivateProviders() {
      await loadProviders();
      renderProvidersList();
    },
    async onActivateUniversaOverview() {
      await loadProviders();
      renderUniversaOverview();
    },
    async onActivateContract() {
      await loadContractView();
    },
    async onActivateDocs() {
      updateCategoryNav();
      updateCategoryChrome();
      await loadConfig();
      await loadDocuments();
    },
    onDeactivateDocs() {
      els.pdfFrame.src = "about:blank";
      els.pdfFrame.hidden = true;
      els.imgPreview.removeAttribute("src");
      els.imgPreview.hidden = true;
    },
    async onActivateImport() {
      await loadImportState();
      connectBrowserWebSocket();
    },
    openCategory,
    async refresh() {
      await loadProviders();
      renderProvidersList();
      renderUniversaOverview();
      await loadConfig();
      await loadDocuments();
      await loadImportState();
    },
  };

  init();
})();

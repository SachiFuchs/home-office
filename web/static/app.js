/* Home-Office Banking & Shell Navigation Frontend Logic */

(() => {
  "use strict";

  const BANK_META = {
    sskm: {
      id: "sskm",
      label: "SSKM",
      fullName: "Stadtsparkasse München",
      formatHint: "Stadtsparkasse München (PSD2 / CSV-CAMT V8)",
      scriptPath: "scripts/sskm_export.py",
      startUrl: "https://www.sskm.de/de/home.html",
      keystoreHint: "z. B. SSKM (leer = manuell)",
      keystoreStorageKey: "sskm.keystoreName",
      defaultExternalWindow: false,
      hasBrowserExport: true,
    },
    dkb: {
      id: "dkb",
      label: "DKB",
      fullName: "Deutsche Kreditbank (DKB)",
      formatHint: "Deutsche Kreditbank (DKB CSV)",
      scriptPath: "scripts/dkb_export.py",
      startUrl: "https://banking.dkb.de/login",
      keystoreHint: "z. B. DKB (leer = manuell)",
      keystoreStorageKey: "dkb.keystoreName",
      defaultExternalWindow: true,
      hasBrowserExport: true,
    },
    paypal: {
      id: "paypal",
      label: "PayPal",
      fullName: "PayPal (PSD2 / Enable Banking)",
      formatHint: "PayPal (PSD2 / Open-Banking API)",
      scriptPath: "",
      startUrl: "https://www.paypal.com",
      keystoreHint: "",
      keystoreStorageKey: "paypal.keystoreName",
      defaultExternalWindow: false,
      hasBrowserExport: false,
    },
  };

  const state = {
    view: "banken",
    banks: [],
    activeBank: "sskm",
    selectedBankId: "sskm",
    accounts: [],
    totalAccounts: 0,
    totalTransactions: 0,
    totalBalance: 0,
    primaryCurrency: "EUR",
    selectedAccountId: null,
    selectedOverviewAccountId: null,
    transactions: [],
    selectedTxnId: null,
    summary: null,
    importState: null,
    deltaDateDirty: false,
    viewport: { width: 1280, height: 820 },
    ws: null,
    wsBank: null,
    wsReconnectTimer: null,
    filterTimer: null,
    activePlaceholderNav: null,
  };

  function getBankMeta(bankId) {
    return BANK_META[bankId] || BANK_META.sskm;
  }

  function isImportView(view) {
    return view === "import-sskm" || view === "import-dkb" || view === "import-paypal";
  }

  function isOverviewView(view) {
    return view === "bank-sskm" || view === "bank-dkb" || view === "bank-paypal";
  }

  function isTxnsView(view) {
    return view === "sskm-umsaetze" || view === "dkb-umsaetze" || view === "paypal-umsaetze";
  }

  const els = {
    workspace: document.getElementById("workspace"),

    // Nav elements
    navBankenCount: document.getElementById("nav-banken-count"),
    navSskmWarn: document.getElementById("nav-sskm-warn"),
    navSskmAccCount: document.getElementById("nav-sskm-acc-count"),
    navSskmTxnsCount: document.getElementById("nav-sskm-txns-count"),
    navDkbWarn: document.getElementById("nav-dkb-warn"),
    navDkbAccCount: document.getElementById("nav-dkb-acc-count"),
    navDkbTxnsCount: document.getElementById("nav-dkb-txns-count"),
    navPaypalWarn: document.getElementById("nav-paypal-warn"),
    navPaypalAccCount: document.getElementById("nav-paypal-acc-count"),
    navPaypalTxnsCount: document.getElementById("nav-paypal-txns-count"),
    browserExportCard: document.getElementById("browser-export-card"),

    // List views
    listViewBanken: document.getElementById("list-view-banken"),
    listViewSskmOverview: document.getElementById("list-view-sskm-overview"),
    listViewAccounts: document.getElementById("list-view-accounts"),
    listViewImport: document.getElementById("list-view-import"),
    listViewBankIng: document.getElementById("list-view-bank-ing"),
    listViewIngDokumente: document.getElementById("list-view-ing-dokumente"),
    listViewIngUpdate: document.getElementById("list-view-ing-update"),
    listViewBankVolksbank: document.getElementById("list-view-bank-volksbank"),
    listViewVolksbankDokumente: document.getElementById("list-view-volksbank-dokumente"),
    listViewVolksbankUpdate: document.getElementById("list-view-volksbank-update"),
    listViewBankAdac: document.getElementById("list-view-bank-adac"),
    listViewAdacDokumente: document.getElementById("list-view-adac-dokumente"),
    listViewAdacUpdate: document.getElementById("list-view-adac-update"),
    listViewInsProviders: document.getElementById("list-view-ins-providers"),
    listViewUniversaOverview: document.getElementById("list-view-universa-overview"),
    listViewUniversaVertrag: document.getElementById("list-view-universa-vertrag"),
    listViewVersicherungen: document.getElementById("list-view-versicherungen"),
    listViewImportUniversa: document.getElementById("list-view-import-universa"),
    listViewStandardLife: document.getElementById("list-view-standard-life"),
    listViewImportStandardLife: document.getElementById("list-view-import-standard-life"),
    listViewAllianz: document.getElementById("list-view-allianz"),
    listViewBmwAltersvorsorge: document.getElementById("list-view-bmw-altersvorsorge"),
    listViewRentenversicherungBfa: document.getElementById("list-view-rentenversicherung-bfa"),
    listViewInsHuk: document.getElementById("list-view-ins-huk"),
    listViewHukDokumente: document.getElementById("list-view-huk-dokumente"),
    listViewHukUpdate: document.getElementById("list-view-huk-update"),
    listViewDienstleister: document.getElementById("list-view-dienstleister"),
    listViewDlEvf: document.getElementById("list-view-dl-evf"),
    listViewDlEvfUpdate: document.getElementById("list-view-dl-evf-update"),
    listViewDlEvfDokumente: document.getElementById("list-view-dl-evf-dokumente"),
    listViewArbeitBmw: document.getElementById("list-view-arbeit-bmw"),
    listViewBmwDokumente: document.getElementById("list-view-bmw-dokumente"),
    listViewAerzte: document.getElementById("list-view-aerzte"),
    listViewAerzteLabor: document.getElementById("list-view-aerzte-labor"),
    listViewAerzteMedikamente: document.getElementById("list-view-aerzte-medikamente"),
    listViewPlaceholder: document.getElementById("list-view-placeholder"),
    listViewIndexInbox: document.getElementById("list-view-index-inbox"),
    listViewIndexHistory: document.getElementById("list-view-index-history"),
    listViewIndexRules: document.getElementById("list-view-index-rules"),

    // Details views
    detailsViewBanken: document.getElementById("details-view-banken"),
    detailsViewSskmOverview: document.getElementById("details-view-sskm-overview"),
    detailsViewTransaction: document.getElementById("details-view-transaction"),
    detailsViewBrowser: document.getElementById("details-view-browser"),
    detailsViewBankIng: document.getElementById("details-view-bank-ing"),
    detailsViewIngDokumente: document.getElementById("details-view-ing-dokumente"),
    detailsViewIngUpdate: document.getElementById("details-view-ing-update"),
    detailsViewBankVolksbank: document.getElementById("details-view-bank-volksbank"),
    detailsViewVolksbankDokumente: document.getElementById("details-view-volksbank-dokumente"),
    detailsViewVolksbankUpdate: document.getElementById("details-view-volksbank-update"),
    detailsViewBankAdac: document.getElementById("details-view-bank-adac"),
    detailsViewAdacDokumente: document.getElementById("details-view-adac-dokumente"),
    detailsViewAdacUpdate: document.getElementById("details-view-adac-update"),
    detailsViewInsProviders: document.getElementById("details-view-ins-providers"),
    detailsViewUniversaOverview: document.getElementById("details-view-universa-overview"),
    detailsViewUniversaVertrag: document.getElementById("details-view-universa-vertrag"),
    detailsViewVersicherungen: document.getElementById("details-view-versicherungen"),
    detailsViewUniversaBrowser: document.getElementById("details-view-universa-browser"),
    detailsViewStandardLife: document.getElementById("details-view-standard-life"),
    detailsViewStandardLifeBrowser: document.getElementById("details-view-standard-life-browser"),
    detailsViewAllianz: document.getElementById("details-view-allianz"),
    detailsViewBmwAltersvorsorge: document.getElementById("details-view-bmw-altersvorsorge"),
    detailsViewRentenversicherungBfa: document.getElementById("details-view-rentenversicherung-bfa"),
    detailsViewInsHuk: document.getElementById("details-view-ins-huk"),
    detailsViewHukDokumente: document.getElementById("details-view-huk-dokumente"),
    detailsViewHukUpdate: document.getElementById("details-view-huk-update"),
    detailsViewDienstleister: document.getElementById("details-view-dienstleister"),
    detailsViewDlEvf: document.getElementById("details-view-dl-evf"),
    detailsViewDlEvfUpdate: document.getElementById("details-view-dl-evf-update"),
    detailsViewDlEvfDokumente: document.getElementById("details-view-dl-evf-dokumente"),
    detailsViewArbeitBmw: document.getElementById("details-view-arbeit-bmw"),
    detailsViewBmwDokumente: document.getElementById("details-view-bmw-dokumente"),
    detailsViewAerzte: document.getElementById("details-view-aerzte"),
    detailsViewAerzteLabor: document.getElementById("details-view-aerzte-labor"),
    detailsViewAerzteMedikamente: document.getElementById("details-view-aerzte-medikamente"),
    detailsViewPlaceholder: document.getElementById("details-view-placeholder"),
    detailsViewIndexInbox: document.getElementById("details-view-index-inbox"),
    detailsViewIndexHistory: document.getElementById("details-view-index-history"),
    detailsViewIndexRules: document.getElementById("details-view-index-rules"),

    // Banken list
    banksSubtitle: document.getElementById("banks-subtitle"),
    banksList: document.getElementById("banks-list"),
    banksDetailsBody: document.getElementById("banks-details-body"),
    banksSumCount: document.getElementById("banks-sum-count"),
    banksSumTxns: document.getElementById("banks-sum-txns"),
    banksSumBalance: document.getElementById("banks-sum-balance"),

    // Bank overview (shared SSKM / DKB)
    sskmOverviewTitle: document.getElementById("sskm-overview-title"),
    sskmOverviewSubtitle: document.getElementById("sskm-overview-subtitle"),
    sskmOverviewCardTitle: document.getElementById("sskm-overview-card-title"),
    sskmSumAccountsLabel: document.getElementById("sskm-sum-accounts-label"),
    sskmFreshnessBanner: document.getElementById("sskm-freshness-banner"),
    sskmOverviewKpis: document.getElementById("sskm-overview-kpis"),
    sskmAccountsTableWrap: document.getElementById("sskm-accounts-table-wrap"),
    sskmOverviewDetailsBody: document.getElementById("sskm-overview-details-body"),
    sskmSumAccounts: document.getElementById("sskm-sum-accounts"),
    sskmSumTxns: document.getElementById("sskm-sum-txns"),
    sskmSumBalance: document.getElementById("sskm-sum-balance"),
    btnSskmQuickImport: document.getElementById("btn-sskm-quick-import"),
    btnSskmQuickTxns: document.getElementById("btn-sskm-quick-txns"),
    btnSskmCardImport: document.getElementById("btn-sskm-card-import"),
    btnSskmCardTxns: document.getElementById("btn-sskm-card-txns"),
    btnImportSskmBack: document.getElementById("btn-import-sskm-back"),
    importViewTitle: document.getElementById("import-view-title"),
    importViewSubtitle: document.getElementById("import-view-subtitle"),
    importScriptSummaryText: document.getElementById("import-script-summary-text"),
    browserPlaceholderTitle: document.getElementById("browser-placeholder-title"),
    browserPlaceholderDesc: document.getElementById("browser-placeholder-desc"),

    // SSKM Umsätze
    accountsViewTitle: document.getElementById("accounts-view-title"),
    accountsViewSubtitle: document.getElementById("accounts-view-subtitle"),
    btnEditActiveAccount: document.getElementById("btn-edit-active-account"),
    filterQuery: document.getElementById("filter-query"),
    filterAccount: document.getElementById("filter-account"),
    filterStatus: document.getElementById("filter-status"),
    filterDateFrom: document.getElementById("filter-date-from"),
    filterDateTo: document.getElementById("filter-date-to"),
    filterMinAmount: document.getElementById("filter-min-amount"),
    filterMaxAmount: document.getElementById("filter-max-amount"),
    btnFilterReset: document.getElementById("btn-filter-reset"),
    txnList: document.getElementById("txn-list"),
    txnDetailsBody: document.getElementById("txn-details-body"),
    sumCount: document.getElementById("sum-count"),
    sumIncome: document.getElementById("sum-income"),
    sumExpense: document.getElementById("sum-expense"),
    sumNet: document.getElementById("sum-net"),

    // SSKM Import
    importStatusPill: document.getElementById("import-status-pill"),
    sskmLoadedUntil: document.getElementById("sskm-loaded-until"),
    sskmLoadedCount: document.getElementById("sskm-loaded-count"),
    optKeystoreName: document.getElementById("opt-keystore-name"),
    optDeltaFrom: document.getElementById("opt-delta-from"),
    btnDeltaClear: document.getElementById("btn-delta-clear"),
    optExternalWindow: document.getElementById("opt-external-window"),
    optIncludePending: document.getElementById("opt-include-pending"),
    btnSskmStart: document.getElementById("btn-sskm-start"),
    btnSskmLogout: document.getElementById("btn-sskm-logout"),
    btnSskmCancel: document.getElementById("btn-sskm-cancel"),

    // PSD2 / Enable Banking
    psd2Card: document.getElementById("psd2-card"),
    psd2CardTitle: document.getElementById("psd2-card-title"),
    psd2StatusText: document.getElementById("psd2-status-text"),
    psd2AccountsHint: document.getElementById("psd2-accounts-hint"),
    optPsd2DryRun: document.getElementById("opt-psd2-dry-run"),
    btnPsd2Sync: document.getElementById("btn-psd2-sync"),
    btnPsd2Connect: document.getElementById("btn-psd2-connect"),
    psd2CallbackBox: document.getElementById("psd2-callback-box"),
    psd2CallbackUrl: document.getElementById("psd2-callback-url"),
    btnPsd2Complete: document.getElementById("btn-psd2-complete"),
    psd2SettingsDetails: document.getElementById("psd2-settings-details"),
    psd2AppId: document.getElementById("psd2-app-id"),
    psd2PemFile: document.getElementById("psd2-pem-file"),
    psd2PemStatus: document.getElementById("psd2-pem-status"),
    psd2RedirectUrl: document.getElementById("psd2-redirect-url"),
    psd2AspspName: document.getElementById("psd2-aspsp-name"),
    btnPsd2Save: document.getElementById("btn-psd2-save"),
    btnPlaceholderStart: document.getElementById("btn-placeholder-start"),
    importInstructionBox: document.getElementById("import-instruction-box"),
    importInstructionText: document.getElementById("import-instruction-text"),
    importStepList: document.getElementById("import-step-list"),
    importSummaryCard: document.getElementById("import-summary-card"),
    importEtlMetrics: document.getElementById("import-etl-metrics"),
    importEtlMeta: document.getElementById("import-etl-meta"),
    importEtlWarnings: document.getElementById("import-etl-warnings"),
    importLogBox: document.getElementById("import-log-box"),
    importScriptCode: document.getElementById("import-script-code"),
    directCsvSelect: document.getElementById("direct-csv-select"),
    directCsvFile: document.getElementById("direct-csv-file"),
    directOptDryRun: document.getElementById("direct-opt-dry-run"),
    directOptPending: document.getElementById("direct-opt-pending"),
    btnDirectEtl: document.getElementById("btn-direct-etl"),
    downloadsCsvInfo: document.getElementById("downloads-csv-info"),
    btnRefreshDownloads: document.getElementById("btn-refresh-downloads"),
    btnImportDownloads: document.getElementById("btn-import-downloads"),

    // Live browser SSKM
    browserCanvas: document.getElementById("browser-canvas"),
    browserPlaceholder: document.getElementById("browser-placeholder"),
    browserUrlBar: document.getElementById("browser-url-bar"),
    browserConnPill: document.getElementById("browser-conn-pill"),
    btnBrowserBack: document.getElementById("btn-browser-back"),
    btnBrowserReload: document.getElementById("btn-browser-reload"),

    // Placeholder view
    placeholderViewTitle: document.getElementById("placeholder-view-title"),
    placeholderViewSubtitle: document.getElementById("placeholder-view-subtitle"),
    placeholderViewBody: document.getElementById("placeholder-view-body"),
    placeholderDetailsTitle: document.getElementById("placeholder-details-title"),
    placeholderDetailsBody: document.getElementById("placeholder-details-body"),

    // Status bar
    statusBadge: document.getElementById("status-badge"),
    statusMessage: document.getElementById("status-message"),
    statusValidation: document.getElementById("status-validation"),
    btnRefreshAll: document.getElementById("btn-refresh-all"),

    // Account modal
    accountModal: document.getElementById("account-modal"),
    accountEditForm: document.getElementById("account-edit-form"),
    editAccountId: document.getElementById("edit-account-id"),
    editAccountName: document.getElementById("edit-account-name"),
    editAccountType: document.getElementById("edit-account-type"),
    editAccountIban: document.getElementById("edit-account-iban"),
    btnModalClose: document.getElementById("btn-modal-close"),
    btnModalCancel: document.getElementById("btn-modal-cancel"),
  };

  // ---------- Helpers ----------

  function escapeHtml(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatMoney(amount, currency = "EUR", showPlus = false) {
    const num = Number(amount || 0);
    const formatted = new Intl.NumberFormat("de-DE", {
      style: "currency",
      currency: currency || "EUR",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(num);
    if (showPlus && num > 0) return `+${formatted}`;
    return formatted;
  }

  function formatDate(iso) {
    if (!iso) return "–";
    const parts = String(iso).split("-");
    if (parts.length === 3) return `${parts[2]}.${parts[1]}.${parts[0]}`;
    return iso;
  }

  function formatDateTime(iso) {
    if (!iso) return "–";
    const s = String(iso);
    if (s.length === 10 && s.includes("-")) return formatDate(s);
    const d = new Date(s);
    if (Number.isNaN(d.getTime())) return s;
    return new Intl.DateTimeFormat("de-DE", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    }).format(d);
  }

  function formatAgeHint(ageHours) {
    if (ageHours === null || ageHours === undefined) return "Noch nie aktualisiert";
    if (ageHours < 1) return "Vor weniger als 1 Stunde";
    if (ageHours < 24) return `Vor ca. ${Math.round(ageHours)} Std.`;
    const days = Math.floor(ageHours / 24);
    const rem = Math.round(ageHours % 24);
    return rem > 0 ? `Vor ${days} Tag${days === 1 ? "" : "en"} und ${rem} Std.` : `Vor ${days} Tag${days === 1 ? "" : "en"}`;
  }

  function renderFreshnessBanner(container, info, options = {}) {
    if (!container) return;
    const isStale = Boolean(info && info.is_stale);
    const label = options.label || "Daten";
    const lastUpdated = info && info.last_updated ? formatDateTime(info.last_updated) : "Noch kein Update";
    const ageText = formatAgeHint(info ? info.age_hours : null);

    container.className = `freshness-banner ${isStale ? "is-stale" : "is-ok"}`;
    const title = isStale
      ? `⚠ ${label} nicht aktuell (> 1 Tag)`
      : `✓ ${label} aktuell`;
    const sub = isStale
      ? `Letzter Update: ${lastUpdated} (${ageText}). Bitte Daten aktualisieren.`
      : `Letzter Update: ${lastUpdated} (${ageText}).`;

    const actionHtml = options.actionLabel
      ? `<button type="button" class="btn ${isStale ? "btn-primary" : "btn-secondary"} btn-sm" data-freshness-action>${escapeHtml(options.actionLabel)}</button>`
      : "";

    container.innerHTML = `
      <div>
        <div class="freshness-title">${escapeHtml(title)}</div>
        <div class="freshness-sub">${escapeHtml(sub)}</div>
      </div>
      ${actionHtml}
    `;

    if (options.onAction) {
      const btn = container.querySelector("[data-freshness-action]");
      if (btn) btn.addEventListener("click", options.onAction);
    }
  }

  function setStatus(level, message) {
    const map = {
      ready: { cls: "status-ready", label: "Ready" },
      working: { cls: "status-working", label: "Working" },
      waiting: { cls: "status-waiting", label: "Waiting" },
      error: { cls: "status-error", label: "Error" },
    };
    const cfg = map[level] || map.ready;
    els.statusBadge.className = `status-badge ${cfg.cls}`;
    els.statusBadge.textContent = cfg.label;
    els.statusMessage.textContent = message || "";
  }

  async function apiJson(url, options = {}) {
    const resp = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const text = await resp.text();
    let data = {};
    try {
      data = text ? JSON.parse(text) : {};
    } catch {
      data = { detail: text };
    }
    if (!resp.ok) {
      throw new Error(data.detail || data.error || `HTTP ${resp.status}`);
    }
    return data;
  }

  // ---------- Resizable Splitters ----------

  function initSplitters() {
    const savedNav = localStorage.getItem("banking.navWidth");
    const savedList = localStorage.getItem("banking.listWidth");
    if (savedNav) document.documentElement.style.setProperty("--nav-width", `${savedNav}px`);
    if (savedList) document.documentElement.style.setProperty("--list-width", `${savedList}px`);

    const setupDrag = (splitterId, cssVar, storageKey, minPx, maxPx, calcWidth) => {
      const el = document.getElementById(splitterId);
      if (!el) return;
      el.addEventListener("mousedown", (e) => {
        e.preventDefault();
        el.classList.add("dragging");
        document.body.classList.add("resizing-col");
        const onMove = (ev) => {
          const width = Math.max(minPx, Math.min(maxPx, calcWidth(ev)));
          document.documentElement.style.setProperty(cssVar, `${width}px`);
          localStorage.setItem(storageKey, String(Math.round(width)));
        };
        const onUp = () => {
          el.classList.remove("dragging");
          document.body.classList.remove("resizing-col");
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    };

    setupDrag("splitter-left", "--nav-width", "banking.navWidth", 140, 420, (ev) => ev.clientX);
    setupDrag("splitter-right", "--list-width", "banking.listWidth", 180, 760, (ev) => {
      const navWidth = document.getElementById("nav-pane").getBoundingClientRect().width;
      return ev.clientX - navWidth - 5;
    });
  }

  // ---------- Navigation Tree ----------

  function clearAllNavActive() {
    document.querySelectorAll("#nav-pane .nav-item").forEach((el) => el.classList.remove("active"));
  }

  function highlightNavId(navId) {
    clearAllNavActive();
    const el = document.getElementById(navId);
    if (el) el.classList.add("active");
  }

  function openPlaceholderView(cfg) {
    state.activePlaceholderNav = cfg.activeNav || null;
    els.placeholderViewTitle.textContent = cfg.title || "Noch nicht implementiert";
    els.placeholderViewSubtitle.textContent = cfg.subtitle || "";
    els.placeholderViewBody.innerHTML = `
      <div class="placeholder-card">
        <h3>${escapeHtml(cfg.cardTitle || cfg.title || "Geplant")}</h3>
        <p>${escapeHtml(cfg.description || "Dieser Bereich ist für eine spätere Erweiterung vorgesehen.")}</p>
        ${cfg.badge ? `<div><span class="pill pill-muted">${escapeHtml(cfg.badge)}</span></div>` : ""}
      </div>
    `;
    els.placeholderDetailsTitle.textContent = cfg.detailsTitle || "Hinweis";
    els.placeholderDetailsBody.innerHTML = `
      <div class="detail-section">
        <h3>Status</h3>
        <p class="subtitle">${escapeHtml(cfg.detailsText || "Noch keine Daten oder Importe angebunden.")}</p>
      </div>
    `;
    switchView("placeholder");
    if (cfg.activeNav) {
      highlightNavId(cfg.activeNav);
    }
  }

  function initNavTree() {
    function setBranchCollapsed(btn, collapsed) {
      const key = btn.getAttribute("data-toggle");
      const target = document.getElementById(`nav-branch-${key}`);
      if (!target) return;
      btn.classList.toggle("collapsed", collapsed);
      btn.setAttribute("aria-expanded", String(!collapsed));
      target.classList.toggle("hidden", collapsed);
    }

    function getLevelButtons(level) {
      return Array.from(document.querySelectorAll(`#nav-pane .nav-level-${level} > .nav-chevron-btn[data-toggle]`));
    }

    function syncLevelToggleButtons() {
      const l1Btns = getLevelButtons(1);
      const l2Btns = getLevelButtons(2);
      const l1Expanded = l1Btns.some((b) => !b.classList.contains("collapsed"));
      const l2Expanded = l1Expanded && l2Btns.some((b) => !b.classList.contains("collapsed"));

      const btn1 = document.getElementById("nav-toggle-level-1");
      const btn2 = document.getElementById("nav-toggle-level-2");
      if (btn1) {
        btn1.classList.toggle("active", l1Expanded);
        btn1.classList.toggle("collapsed", !l1Expanded);
        btn1.setAttribute("aria-pressed", String(l1Expanded));
      }
      if (btn2) {
        btn2.classList.toggle("active", l2Expanded);
        btn2.classList.toggle("collapsed", !l2Expanded);
        btn2.setAttribute("aria-pressed", String(l2Expanded));
      }
    }

    document.querySelectorAll(".nav-chevron-btn[data-toggle]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const nextCollapsed = !btn.classList.contains("collapsed");
        setBranchCollapsed(btn, nextCollapsed);
        syncLevelToggleButtons();
      });
    });

    document.querySelectorAll(".nav-level-toggle-btn[data-nav-level]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const level = Number(btn.getAttribute("data-nav-level"));
        const isCurrentlyExpanded = btn.classList.contains("active");
        const nextCollapsed = isCurrentlyExpanded;

        if (level === 2 && !nextCollapsed) {
          // Ensure level 1 is visible when expanding level 2
          getLevelButtons(1).forEach((b) => setBranchCollapsed(b, false));
        }
        getLevelButtons(level).forEach((b) => setBranchCollapsed(b, nextCollapsed));
        syncLevelToggleButtons();
      });
    });

    syncLevelToggleButtons();

    document.querySelectorAll("[data-nav]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const nav = btn.getAttribute("data-nav");
        if (nav === "banken") {
          switchView("banken");
        } else if (nav === "bank-sskm") {
          setActiveBank("sskm");
          switchView("bank-sskm");
        } else if (nav === "sskm-umsaetze") {
          setActiveBank("sskm");
          state.selectedAccountId = null;
          if (els.filterAccount) els.filterAccount.value = "";
          switchView("sskm-umsaetze");
          loadTransactions();
        } else if (nav === "bank-dkb") {
          setActiveBank("dkb");
          switchView("bank-dkb");
        } else if (nav === "dkb-umsaetze") {
          setActiveBank("dkb");
          state.selectedAccountId = null;
          if (els.filterAccount) els.filterAccount.value = "";
          switchView("dkb-umsaetze");
          loadTransactions();
        } else if (nav === "bank-paypal") {
          setActiveBank("paypal");
          switchView("bank-paypal");
        } else if (nav === "paypal-umsaetze") {
          setActiveBank("paypal");
          state.selectedAccountId = null;
          if (els.filterAccount) els.filterAccount.value = "";
          switchView("paypal-umsaetze");
          loadTransactions();
        } else if (nav === "bank-ing") {
          switchView("bank-ing");
        } else if (nav === "ing-dokumente") {
          switchView("ing-dokumente");
        } else if (nav === "ing-update") {
          switchView("ing-update");
        } else if (nav === "bank-volksbank") {
          switchView("bank-volksbank");
        } else if (nav === "volksbank-dokumente") {
          switchView("volksbank-dokumente");
        } else if (nav === "volksbank-update") {
          switchView("volksbank-update");
        } else if (nav === "bank-adac") {
          switchView("bank-adac");
        } else if (nav === "adac-dokumente") {
          switchView("adac-dokumente");
        } else if (nav === "adac-update") {
          switchView("adac-update");
        } else if (nav === "versicherungen") {
          if (window.HomeOfficeInsurance?.setGroupFilter) {
            window.HomeOfficeInsurance.setGroupFilter(null);
          }
          switchView("versicherungen-list");
        } else if (nav === "ins-group-kranken") {
          if (window.HomeOfficeInsurance?.setGroupFilter) {
            window.HomeOfficeInsurance.setGroupFilter("krankenversicherung");
          }
          switchView("versicherungen-list");
          highlightNavId("nav-ins-group-kranken");
        } else if (nav === "ins-group-sach") {
          if (window.HomeOfficeInsurance?.setGroupFilter) {
            window.HomeOfficeInsurance.setGroupFilter("sachversicherung");
          }
          switchView("versicherungen-list");
          highlightNavId("nav-ins-group-sach");
        } else if (nav === "ins-group-leben") {
          if (window.HomeOfficeInsurance?.setGroupFilter) {
            window.HomeOfficeInsurance.setGroupFilter("lebensversicherung");
          }
          switchView("versicherungen-list");
          highlightNavId("nav-ins-group-leben");
        } else if (nav === "ins-universa") {
          switchView("ins-universa");
        } else if (nav === "universa-vertrag") {
          switchView("universa-vertrag");
        } else if (nav === "ins-huk") {
          switchView("ins-huk");
        } else if (nav === "huk-dokumente") {
          switchView("huk-dokumente");
        } else if (nav === "huk-update") {
          switchView("huk-update");
        } else if (nav === "ins-standard-life") {
          switchView("ins-standard-life");
        } else if (nav === "ins-bmw-altersvorsorge") {
          switchView("ins-bmw-altersvorsorge");
        } else if (nav === "ins-allianz") {
          switchView("ins-allianz");
        } else if (nav === "ins-rentenversicherung-bfa") {
          switchView("ins-rentenversicherung-bfa");
        } else if (nav === "ins-landwirtschaftliche-bg") {
          openPlaceholderView({
            activeNav: "nav-ins-landwirtschaftliche-bg",
            title: "Landwirtschaftliche Berufsgenossenschaft · Später",
            subtitle: "Lebens- und Rentenversicherung (geplant)",
            cardTitle: "Landwirtschaftliche Berufsgenossenschaft folgt später",
            description: "Dokumente: D:\\Users\\Sachindra\\Documents\\Versicherungen\\Landwirtschaftliche Berufsgenossenschaft",
            badge: "Später",
            detailsTitle: "Landwirtschaftliche Berufsgenossenschaft",
            detailsText: "Kategorie: Lebens- und Rentenversicherung · Ordner: D:\\Users\\Sachindra\\Documents\\Versicherungen\\Landwirtschaftliche Berufsgenossenschaft",
          });
        } else if (nav === "ins-bvv") {
          openPlaceholderView({
            activeNav: "nav-ins-bvv",
            title: "BVV Bankenversicherungsverein · Später",
            subtitle: "Lebens- und Rentenversicherung (geplant)",
            cardTitle: "BVV Bankenversicherungsverein folgt später",
            description: "Dokumente: D:\\Users\\Sachindra\\Documents\\Versicherungen\\BVV Bankenversicherungsverein",
            badge: "Später",
            detailsTitle: "BVV Bankenversicherungsverein",
            detailsText: "Kategorie: Lebens- und Rentenversicherung · Ordner: D:\\Users\\Sachindra\\Documents\\Versicherungen\\BVV Bankenversicherungsverein",
          });
        } else if (nav === "aerzte-labor") {
          switchView("aerzte-labor");
        } else if (nav === "aerzte-medikamente") {
          switchView("aerzte-medikamente");
        } else if (nav === "dienstleister") {
          switchView("dienstleister");
        } else if (nav === "dl-evf") {
          switchView("dl-evf");
        } else if (nav === "dl-evf-update") {
          switchView("dl-evf-update");
        } else if (nav === "dl-evf-dokumente") {
          switchView("dl-evf-dokumente");
        } else if (nav === "dl-swm") {
          switchView("dl-swm");
        } else if (nav === "dl-swm-update") {
          switchView("dl-swm-update");
        } else if (nav === "dl-swm-dokumente") {
          switchView("dl-swm-dokumente");
        } else if (nav === "dl-telekom") {
          switchView("dl-telekom");
        } else if (nav === "dl-telekom-update") {
          switchView("dl-telekom-update");
        } else if (nav === "dl-telekom-dokumente") {
          switchView("dl-telekom-dokumente");
        } else if (nav === "dl-handyvertrag") {
          switchView("dl-handyvertrag");
        } else if (nav === "dl-handyvertrag-update") {
          switchView("dl-handyvertrag-update");
        } else if (nav === "dl-handyvertrag-dokumente") {
          switchView("dl-handyvertrag-dokumente");
        } else if (nav === "arbeit-bmw") {
          switchView("arbeit-bmw");
        } else if (nav === "bmw-dokumente") {
          switchView("bmw-dokumente");
        } else if (nav === "index-inbox" || nav === "index-history" || nav === "index-rules") {
          switchView(nav);
        }
      });
    });

    // Bank quick action buttons (SSKM / DKB)
    const goImport = () => switchView(`import-${state.activeBank}`);
    const goAllTxns = () => {
      state.selectedAccountId = null;
      if (els.filterAccount) els.filterAccount.value = "";
      switchView(`${state.activeBank}-umsaetze`);
      loadTransactions();
    };
    if (els.btnSskmQuickImport) els.btnSskmQuickImport.addEventListener("click", goImport);
    if (els.btnSskmCardImport) els.btnSskmCardImport.addEventListener("click", goImport);
    if (els.btnSskmQuickTxns) els.btnSskmQuickTxns.addEventListener("click", goAllTxns);
    if (els.btnSskmCardTxns) els.btnSskmCardTxns.addEventListener("click", goAllTxns);
    if (els.btnImportSskmBack) els.btnImportSskmBack.addEventListener("click", () => switchView(`bank-${state.activeBank}`));
  }

  function setActiveBank(bankId) {
    const normalized = BANK_META[bankId] ? bankId : "sskm";
    const changed = state.activeBank !== normalized;
    state.activeBank = normalized;
    const bank = getBankById(normalized);
    state.accounts = bank ? bank.accounts || [] : [];
    if (changed) {
      state.selectedOverviewAccountId = null;
      state.selectedAccountId = null;
      state.importState = null;
      state.deltaDateDirty = false;
      if (els.optExternalWindow) {
        els.optExternalWindow.checked = Boolean(getBankMeta(normalized).defaultExternalWindow);
      }
      if (state.ws && state.wsBank !== normalized) {
        try {
          state.ws.close();
        } catch {
          // ignore
        }
        state.ws = null;
        state.wsBank = null;
      }
    }
    syncBankImportLabels(normalized);
    populateAccountFilter();
    updateAccountHeader();
  }

  function syncBankImportLabels(bankId) {
    const meta = getBankMeta(bankId);
    if (els.importViewTitle) els.importViewTitle.textContent = `${meta.label} · Import`;
    if (els.importViewSubtitle) els.importViewSubtitle.textContent = meta.formatHint;
    if (els.btnImportSskmBack) els.btnImportSskmBack.textContent = `← Zurück zu ${meta.label}`;
    if (els.btnSskmStart) els.btnSskmStart.textContent = `${meta.label}-Import starten`;
    if (els.btnPlaceholderStart) els.btnPlaceholderStart.textContent = `${meta.label}-Import starten`;
    if (els.browserPlaceholderTitle) els.browserPlaceholderTitle.textContent = `${meta.label} Live-Browser`;
    if (els.browserPlaceholderDesc) {
      els.browserPlaceholderDesc.textContent = `Starte den Import links, um die ${meta.label}-Seite hier live zu sehen und direkt darin einzuloggen.`;
    }
    if (els.importScriptSummaryText) {
      els.importScriptSummaryText.textContent = `Skript-Anzeige (${meta.scriptPath} · read-only)`;
    }
    if (els.browserUrlBar && (!state.importState || !state.importState.current_url)) {
      els.browserUrlBar.value = meta.startUrl;
    }
    if (els.optKeystoreName) {
      els.optKeystoreName.placeholder = meta.keystoreHint;
      els.optKeystoreName.value = localStorage.getItem(meta.keystoreStorageKey) || "";
    }
    if (els.psd2CardTitle) {
      els.psd2CardTitle.textContent = `${meta.label} · PSD2 / Open-Banking (Enable Banking)`;
    }
    if (els.btnPsd2Sync) {
      els.btnPsd2Sync.textContent = `${meta.label} Umsätze per API abrufen`;
    }
    if (els.btnPsd2Connect) {
      els.btnPsd2Connect.textContent = `${meta.label} per PSD2 verbinden / erneuern`;
    }
    if (els.btnImportDownloads) {
      els.btnImportDownloads.textContent = `Neueste ${meta.label}-CSV aus Downloads importieren`;
    }
    if (els.psd2CallbackBox) {
      els.psd2CallbackBox.hidden = true;
    }
    if (els.browserExportCard) {
      els.browserExportCard.hidden = !meta.hasBrowserExport;
    }
    if (els.importInstructionBox) {
      els.importInstructionBox.hidden = !meta.hasBrowserExport;
    }
    const stepsDetails = document.getElementById("import-steps-details");
    if (stepsDetails) stepsDetails.hidden = !meta.hasBrowserExport;
    const scriptDetails = document.getElementById("import-script-details");
    if (scriptDetails) scriptDetails.hidden = !meta.hasBrowserExport;
  }

  function switchView(view) {
    const prevView = state.view;
    state.view = view;
    if (prevView === "versicherungen" && view !== "versicherungen" && window.HomeOfficeInsurance?.onDeactivateDocs) {
      window.HomeOfficeInsurance.onDeactivateDocs();
    }
    if (prevView === "aerzte" && view !== "aerzte" && window.HomeOfficeDocs?.onDeactivate) {
      window.HomeOfficeDocs.onDeactivate();
    }
    if ((prevView === "aerzte-labor" || prevView === "aerzte-medikamente") && view !== "aerzte-labor" && view !== "aerzte-medikamente" && els.workspace) {
      els.workspace.classList.remove("workspace-lab-wide");
    }
    const map = [
      ["banken", els.listViewBanken, els.detailsViewBanken],
      ["bank-overview", els.listViewSskmOverview, els.detailsViewSskmOverview],
      ["bank-umsaetze", els.listViewAccounts, els.detailsViewTransaction],
      ["bank-import", els.listViewImport, els.detailsViewBrowser],
      ["bank-ing", els.listViewBankIng, els.detailsViewBankIng],
      ["ing-dokumente", els.listViewIngDokumente, els.detailsViewIngDokumente],
      ["ing-update", els.listViewIngUpdate, els.detailsViewIngUpdate],
      ["bank-volksbank", els.listViewBankVolksbank, els.detailsViewBankVolksbank],
      ["volksbank-dokumente", els.listViewVolksbankDokumente, els.detailsViewVolksbankDokumente],
      ["volksbank-update", els.listViewVolksbankUpdate, els.detailsViewVolksbankUpdate],
      ["bank-adac", els.listViewBankAdac, els.detailsViewBankAdac],
      ["adac-dokumente", els.listViewAdacDokumente, els.detailsViewAdacDokumente],
      ["adac-update", els.listViewAdacUpdate, els.detailsViewAdacUpdate],
      ["versicherungen-list", els.listViewInsProviders, els.detailsViewInsProviders],
      ["ins-universa", els.listViewUniversaOverview, els.detailsViewUniversaOverview],
      ["universa-vertrag", els.listViewUniversaVertrag, els.detailsViewUniversaVertrag],
      ["versicherungen", els.listViewVersicherungen, els.detailsViewVersicherungen],
      ["import-universa", els.listViewImportUniversa, els.detailsViewUniversaBrowser],
      ["ins-standard-life", els.listViewStandardLife, els.detailsViewStandardLife],
      ["import-standard-life", els.listViewImportStandardLife, els.detailsViewStandardLifeBrowser],
      ["ins-allianz", els.listViewAllianz, els.detailsViewAllianz],
      ["ins-bmw-altersvorsorge", els.listViewBmwAltersvorsorge, els.detailsViewBmwAltersvorsorge],
      ["ins-rentenversicherung-bfa", els.listViewRentenversicherungBfa, els.detailsViewRentenversicherungBfa],
      ["ins-huk", els.listViewInsHuk, els.detailsViewInsHuk],
      ["huk-dokumente", els.listViewHukDokumente, els.detailsViewHukDokumente],
      ["huk-update", els.listViewHukUpdate, els.detailsViewHukUpdate],
      ["dienstleister", els.listViewDienstleister, els.detailsViewDienstleister],
      ["dl-evf", els.listViewDlEvf, els.detailsViewDlEvf],
      ["dl-evf-update", els.listViewDlEvfUpdate, els.detailsViewDlEvfUpdate],
      ["dl-evf-dokumente", els.listViewDlEvfDokumente, els.detailsViewDlEvfDokumente],
      ["arbeit-bmw", els.listViewArbeitBmw, els.detailsViewArbeitBmw],
      ["bmw-dokumente", els.listViewBmwDokumente, els.detailsViewBmwDokumente],
      ["aerzte", els.listViewAerzte, els.detailsViewAerzte],
      ["aerzte-labor", els.listViewAerzteLabor, els.detailsViewAerzteLabor],
      ["aerzte-medikamente", els.listViewAerzteMedikamente, els.detailsViewAerzteMedikamente],
      ["placeholder", els.listViewPlaceholder, els.detailsViewPlaceholder],
      ["index-inbox", els.listViewIndexInbox, els.detailsViewIndexInbox],
      ["index-history", els.listViewIndexHistory, els.detailsViewIndexHistory],
      ["index-rules", els.listViewIndexRules, els.detailsViewIndexRules],
    ];

    const effectiveKey = isOverviewView(view)
      ? "bank-overview"
      : isTxnsView(view)
        ? "bank-umsaetze"
        : isImportView(view)
          ? "bank-import"
          : view === "dl-swm" || view === "dl-telekom" || view === "dl-handyvertrag"
            ? "dl-evf"
            : view === "dl-swm-update" || view === "dl-telekom-update" || view === "dl-handyvertrag-update"
              ? "dl-evf-update"
              : view === "dl-swm-dokumente" || view === "dl-telekom-dokumente" || view === "dl-handyvertrag-dokumente"
                ? "dl-evf-dokumente"
                : view;

    for (const [key, listEl, detEl] of map) {
      const active = effectiveKey === key;
      if (listEl) listEl.hidden = !active;
      if (detEl) detEl.hidden = !active;
    }

    const navHighlightMap = {
      banken: "nav-banken",
      "bank-sskm": "nav-bank-sskm",
      "import-sskm": "nav-bank-sskm",
      "sskm-umsaetze": "nav-sskm-umsaetze",
      "bank-dkb": "nav-bank-dkb",
      "import-dkb": "nav-bank-dkb",
      "dkb-umsaetze": "nav-dkb-umsaetze",
      "bank-paypal": "nav-bank-paypal",
      "import-paypal": "nav-bank-paypal",
      "paypal-umsaetze": "nav-paypal-umsaetze",
      "bank-ing": "nav-bank-ing",
      "ing-dokumente": "nav-ing-dokumente",
      "ing-update": "nav-ing-update",
      "bank-volksbank": "nav-bank-volksbank",
      "volksbank-dokumente": "nav-volksbank-dokumente",
      "volksbank-update": "nav-volksbank-update",
      "bank-adac": "nav-bank-adac",
      "adac-dokumente": "nav-adac-dokumente",
      "adac-update": "nav-adac-update",
      "versicherungen-list": "nav-versicherungen",
      "ins-universa": "nav-ins-universa",
      "import-universa": "nav-ins-universa",
      "universa-vertrag": "nav-universa-vertrag",
      "ins-standard-life": "nav-ins-standard-life",
      "import-standard-life": "nav-ins-standard-life",
      "ins-allianz": "nav-ins-allianz",
      "ins-bmw-altersvorsorge": "nav-ins-bmw-altersvorsorge",
      "ins-rentenversicherung-bfa": "nav-ins-rentenversicherung-bfa",
      "ins-huk": "nav-ins-huk",
      "huk-dokumente": "nav-huk-dokumente",
      "huk-update": "nav-huk-update",
      "aerzte-labor": "nav-aerzte-labor-auswertung",
      "aerzte-medikamente": "nav-aerzte-medikamente",
      dienstleister: "nav-dienstleister",
      "dl-evf": "nav-dl-evf",
      "dl-evf-update": "nav-dl-evf-update",
      "dl-evf-dokumente": "nav-dl-evf-dokumente",
      "dl-swm": "nav-dl-swm",
      "dl-swm-update": "nav-dl-swm-update",
      "dl-swm-dokumente": "nav-dl-swm-dokumente",
      "dl-telekom": "nav-dl-telekom",
      "dl-telekom-update": "nav-dl-telekom-update",
      "dl-telekom-dokumente": "nav-dl-telekom-dokumente",
      "dl-handyvertrag": "nav-dl-handyvertrag",
      "dl-handyvertrag-update": "nav-dl-handyvertrag-update",
      "dl-handyvertrag-dokumente": "nav-dl-handyvertrag-dokumente",
      "arbeit-bmw": "nav-arbeit-bmw",
      "bmw-dokumente": "nav-bmw-dokumente",
      "index-inbox": "nav-index-inbox",
      "index-history": "nav-index-history",
      "index-rules": "nav-index-rules",
    };
    if (navHighlightMap[view]) {
      highlightNavId(navHighlightMap[view]);
    } else if (view !== "aerzte" && view !== "versicherungen" && view !== "placeholder") {
      clearAllNavActive();
    }

    if (view === "banken") {
      renderBanksList();
    } else if (isOverviewView(view)) {
      const bankId = view.replace(/^bank-/, "");
      setActiveBank(bankId);
      renderSskmOverview();
    } else if (isImportView(view)) {
      const bankId = view.replace(/^import-/, "");
      setActiveBank(bankId);
      if (getBankMeta(bankId).hasBrowserExport) {
        loadImportScript();
        loadImportState();
        connectBrowserWebSocket();
      }
      loadPsd2Status();
      loadDownloadsCsvInfo();
    } else if (view === "versicherungen-list" && window.HomeOfficeInsurance) {
      window.HomeOfficeInsurance.onActivateProviders();
    } else if (view === "ins-universa" && window.HomeOfficeInsurance) {
      window.HomeOfficeInsurance.onActivateUniversaOverview();
    } else if (view === "universa-vertrag" && window.HomeOfficeInsurance) {
      window.HomeOfficeInsurance.onActivateContract();
    } else if (view === "versicherungen" && window.HomeOfficeInsurance) {
      window.HomeOfficeInsurance.onActivateDocs();
    } else if (view === "import-universa" && window.HomeOfficeInsurance) {
      window.HomeOfficeInsurance.onActivateImport();
    } else if (view === "ins-standard-life" && window.HomeOfficeStandardLife) {
      window.HomeOfficeStandardLife.onActivateOverview();
    } else if (view === "import-standard-life" && window.HomeOfficeStandardLife) {
      window.HomeOfficeStandardLife.onActivateImport();
    } else if (view === "ins-allianz" && window.HomeOfficeAllianz) {
      window.HomeOfficeAllianz.onActivateOverview();
    } else if (view === "ins-bmw-altersvorsorge" && window.HomeOfficeBmwAltersvorsorge) {
      window.HomeOfficeBmwAltersvorsorge.onActivateOverview();
    } else if (view === "ins-rentenversicherung-bfa" && window.HomeOfficeRentenversicherungBfa) {
      window.HomeOfficeRentenversicherungBfa.onActivateOverview();
    } else if (view === "ins-huk" && window.HomeOfficeHuk) {
      window.HomeOfficeHuk.onActivateOverview();
    } else if (view === "huk-dokumente" && window.HomeOfficeHuk) {
      window.HomeOfficeHuk.onActivateDocs();
    } else if (view === "huk-update" && window.HomeOfficeHuk) {
      window.HomeOfficeHuk.onActivateUpdate();
    } else if (view === "arbeit-bmw" && window.HomeOfficeArbeit) {
      window.HomeOfficeArbeit.onActivateOverview();
    } else if (view === "bmw-dokumente" && window.HomeOfficeArbeit) {
      window.HomeOfficeArbeit.onActivateDocs();
    } else if (view === "aerzte" && window.HomeOfficeDocs) {
      window.HomeOfficeDocs.onActivate();
    } else if (view === "aerzte-labor" && window.HomeOfficeLabAnalytics) {
      window.HomeOfficeLabAnalytics.onActivate();
    } else if (view === "aerzte-medikamente" && window.HomeOfficeMedicationAnalytics) {
      window.HomeOfficeMedicationAnalytics.onActivate();
    } else if (view === "dienstleister" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviders();
    } else if (view === "dl-evf" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderOverview("evf");
    } else if (view === "dl-evf-update" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderUpdate("evf");
    } else if (view === "dl-evf-dokumente" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderDocs("evf");
    } else if (view === "dl-swm" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderOverview("swm");
    } else if (view === "dl-swm-update" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderUpdate("swm");
    } else if (view === "dl-swm-dokumente" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderDocs("swm");
    } else if (view === "dl-telekom" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderOverview("telekom");
    } else if (view === "dl-telekom-update" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderUpdate("telekom");
    } else if (view === "dl-telekom-dokumente" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderDocs("telekom");
    } else if (view === "dl-handyvertrag" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderOverview("handyvertrag");
    } else if (view === "dl-handyvertrag-update" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderUpdate("handyvertrag");
    } else if (view === "dl-handyvertrag-dokumente" && window.HomeOfficeDienstleister) {
      window.HomeOfficeDienstleister.onActivateProviderDocs("handyvertrag");
    } else if (view === "bank-ing" && window.HomeOfficeIng) {
      window.HomeOfficeIng.onActivateOverview();
    } else if (view === "ing-dokumente" && window.HomeOfficeIng) {
      window.HomeOfficeIng.onActivateDocs();
    } else if (view === "ing-update" && window.HomeOfficeIng) {
      window.HomeOfficeIng.onActivateUpdate();
    } else if (view === "bank-volksbank" && window.HomeOfficeVolksbank) {
      window.HomeOfficeVolksbank.onActivateOverview();
    } else if (view === "volksbank-dokumente" && window.HomeOfficeVolksbank) {
      window.HomeOfficeVolksbank.onActivateDocs();
    } else if (view === "volksbank-update" && window.HomeOfficeVolksbank) {
      window.HomeOfficeVolksbank.onActivateUpdate();
    } else if (view === "bank-adac" && window.HomeOfficeAdac) {
      window.HomeOfficeAdac.onActivateOverview();
    } else if (view === "adac-dokumente" && window.HomeOfficeAdac) {
      window.HomeOfficeAdac.onActivateDocs();
    } else if (view === "adac-update" && window.HomeOfficeAdac) {
      window.HomeOfficeAdac.onActivateUpdate();
    } else if (view === "index-inbox" && window.HomeOfficeIndexClient) {
      window.HomeOfficeIndexClient.onActivateInbox();
    } else if (view === "index-history" && window.HomeOfficeIndexClient) {
      window.HomeOfficeIndexClient.onActivateHistory();
    } else if (view === "index-rules" && window.HomeOfficeIndexClient) {
      window.HomeOfficeIndexClient.onActivateRules();
    }
  }

  window.HomeOfficeShell = {
    switchView,
    openPlaceholderView,
    highlightNavId,
    clearAllNavActive,
    setStatus,
    apiJson,
    escapeHtml,
    formatMoney,
    formatDate,
    formatDateTime,
    formatAgeHint,
    renderFreshnessBanner,
    loadStatus,
  };

  // ---------- Status & Banks ----------

  async function loadStatus() {
    try {
      const data = await apiJson("/api/status");
      setStatus(data.state, data.message);
      if (data.validation) {
        const ok = data.validation.ok;
        const errs = (data.validation.errors || []).length;
        const warns = (data.validation.warnings || []).length;
        els.statusValidation.textContent = ok
          ? warns > 0
            ? `Daten OK (${warns} Warnung${warns === 1 ? "" : "en"})`
            : "Daten OK"
          : `Validierung: ${errs} Fehler`;
        const c = data.validation.counts || {};
        const setTxt = (id, val) => {
          const el = document.getElementById(id);
          if (el && val !== undefined) el.textContent = String(val);
        };
        setTxt("nav-index-total-count", c.index_inbox);
        setTxt("nav-index-inbox-count", c.index_inbox);
        setTxt("nav-index-history-count", c.index_documents);
        setTxt("nav-index-rules-count", c.index_rules);
      }
    } catch (err) {
      setStatus("error", `Status-Fehler: ${err.message}`);
    }
  }

  function getBankById(bankId) {
    return state.banks.find((b) => b.id === bankId) || null;
  }

  function updateBankNavBadge(bank, accEl, txnsEl, warnEl, label) {
    if (!bank) return;
    if (accEl) accEl.textContent = String(bank.account_count ?? 0);
    if (txnsEl) txnsEl.textContent = String(bank.transaction_count ?? 0);
    if (warnEl) {
      warnEl.hidden = !bank.is_stale;
      warnEl.title = bank.last_updated
        ? `Letzter ${label}-Update: ${formatDateTime(bank.last_updated)} (> 1 Tag alt)`
        : `${label} wurde noch nie aktualisiert`;
    }
  }

  async function loadBanks() {
    const data = await apiJson("/api/banks");
    state.banks = data.banks || [];
    const active = getBankById(state.activeBank) || getBankById("sskm");
    state.accounts = active ? active.accounts || [] : [];
    state.totalAccounts = Number(data.total_accounts || 0);
    state.totalTransactions = Number(data.total_transactions || 0);
    state.totalBalance = Number(data.total_balance || 0);
    state.primaryCurrency = data.currency || "EUR";

    if (els.navBankenCount) els.navBankenCount.textContent = String(state.banks.length);
    updateBankNavBadge(getBankById("sskm"), els.navSskmAccCount, els.navSskmTxnsCount, els.navSskmWarn, "SSKM");
    updateBankNavBadge(getBankById("dkb"), els.navDkbAccCount, els.navDkbTxnsCount, els.navDkbWarn, "DKB");
    updateBankNavBadge(
      getBankById("paypal"),
      els.navPaypalAccCount,
      els.navPaypalTxnsCount,
      els.navPaypalWarn,
      "PayPal"
    );

    populateAccountFilter();
    updateAccountHeader();
    if (state.view === "banken") renderBanksList();
    if (isOverviewView(state.view)) renderSskmOverview();
  }

  function populateAccountFilter() {
    if (!els.filterAccount) return;
    const meta = getBankMeta(state.activeBank);
    const current = state.selectedAccountId || els.filterAccount.value || "";
    const opts = [`<option value="">Alle ${meta.label}-Konten (${state.accounts.length})</option>`];
    for (const acc of state.accounts) {
      opts.push(`<option value="${escapeHtml(acc.id)}">${escapeHtml(acc.name)}</option>`);
    }
    els.filterAccount.innerHTML = opts.join("");
    if (current && state.accounts.some((a) => a.id === current)) {
      els.filterAccount.value = current;
    } else {
      els.filterAccount.value = "";
    }
  }

  // ---------- View: Banken Liste ----------

  function renderBanksList() {
    if (!els.banksList) return;
    const activeBanks = state.banks.filter((b) => b.implemented);
    els.banksSubtitle.textContent = `${activeBanks.length} aktiv · ${state.banks.length - activeBanks.length} geplant`;
    els.banksSumCount.textContent = String(state.totalAccounts);
    els.banksSumTxns.textContent = String(state.totalTransactions);
    els.banksSumBalance.textContent = formatMoney(state.totalBalance, state.primaryCurrency, false);
    els.banksSumBalance.className = `summary-value ${state.totalBalance > 0 ? "amount-pos" : state.totalBalance < 0 ? "amount-neg" : ""}`;

    const rowsHtml = state.banks
      .map((bank) => {
        const selected = bank.id === state.selectedBankId ? "selected" : "";
        let statusHtml = "";
        if (!bank.implemented) {
          statusHtml = `<span class="pill pill-muted">${escapeHtml(bank.status_label)}</span>`;
        } else if (bank.is_stale) {
          statusHtml = `<span class="pill pill-warn" title="Älter als 1 Tag">⚠ Veraltet</span>`;
        } else {
          statusHtml = `<span class="pill pill-ok">Aktuell</span>`;
        }

        const balHtml =
          bank.implemented && bank.total_balance !== null
            ? `<span class="acc-balance ${bank.total_balance > 0 ? "amount-pos" : "amount-neg"}">${escapeHtml(formatMoney(bank.total_balance, bank.currency || "EUR", false))}</span>`
            : `<span class="subtitle">–</span>`;

        const updateHtml = bank.implemented
          ? `<div class="acc-update-main">${escapeHtml(formatDateTime(bank.last_updated))}</div>
             <div class="acc-update-sub">${escapeHtml(formatAgeHint(bank.age_hours))}</div>`
          : `<div class="acc-update-sub">${escapeHtml(bank.status_label)}</div>`;

        const actionBtn = bank.implemented
          ? `<div style="margin-top:4px;"><a href="#bank-${escapeHtml(bank.id)}" class="account-link-btn" data-open-bank="${escapeHtml(bank.id)}">Öffnen →</a></div>`
          : `<div class="acc-update-sub">Geplant</div>`;

        return `
          <tr class="${selected}" data-bank-row="${escapeHtml(bank.id)}">
            <td>
              <div class="acc-name-main">${escapeHtml(bank.name)}</div>
              <div class="acc-name-sub">${escapeHtml(bank.full_name)}${bank.implemented ? ` · ${bank.account_count} Konto(en)` : ""}</div>
            </td>
            <td>
              ${updateHtml}
              <div style="margin-top:3px;">${statusHtml}</div>
            </td>
            <td class="col-right">
              ${balHtml}
              ${actionBtn}
            </td>
          </tr>
        `;
      })
      .join("");

    els.banksList.innerHTML = `
      <table class="accounts-table">
        <thead>
          <tr>
            <th>Bank</th>
            <th>Update / Status</th>
            <th class="col-right">Kontostand</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    `;

    els.banksList.querySelectorAll("tr[data-bank-row]").forEach((row) => {
      row.addEventListener("click", () => {
        const bankId = row.getAttribute("data-bank-row");
        state.selectedBankId = bankId;
        els.banksList.querySelectorAll("tr[data-bank-row]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-bank-row") === bankId);
        });
        const bank = state.banks.find((b) => b.id === bankId);
        if (bank) renderBankDetails(bank);
      });
      row.addEventListener("dblclick", () => {
        const bankId = row.getAttribute("data-bank-row");
        if (bankId === "ing" || bankId === "volksbank" || bankId === "adac") {
          switchView(`bank-${bankId}`);
        } else if (BANK_META[bankId]) {
          switchView(`bank-${bankId}`);
        }
      });
    });

    els.banksList.querySelectorAll("[data-open-bank]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        const bankId = link.getAttribute("data-open-bank");
        if (bankId === "ing" || bankId === "volksbank" || bankId === "adac") {
          switchView(`bank-${bankId}`);
        } else if (BANK_META[bankId]) {
          switchView(`bank-${bankId}`);
        }
      });
    });

    const activeBank = state.banks.find((b) => b.id === state.selectedBankId) || state.banks[0];
    if (activeBank) renderBankDetails(activeBank);
  }

  function renderBankDetails(bank) {
    if (!els.banksDetailsBody) return;
    if (!bank.implemented) {
      els.banksDetailsBody.innerHTML = `
        <div class="placeholder-card">
          <h3>${escapeHtml(bank.full_name)}</h3>
          <p>Diese Bank ist noch nicht implementiert. Sobald die Anbindung fertig ist, erscheinen hier Konten, Kontostände, Update-Status und Schnellaufrufe.</p>
          <div><span class="pill pill-muted">${escapeHtml(bank.status_label)}</span></div>
        </div>
      `;
      return;
    }

    const bal = Number(bank.total_balance || 0);
    const balCls = bal > 0 ? "amount-pos" : "amount-neg";
    const statusPill = bank.is_stale
      ? `<span class="pill pill-warn">⚠ Update älter als 1 Tag</span>`
      : `<span class="pill pill-ok">✓ Aktuell</span>`;

    const isDocBank =
      bank.kind === "loan" ||
      bank.kind === "multi_account" ||
      bank.kind === "credit_card" ||
      bank.id === "ing" ||
      bank.id === "volksbank" ||
      bank.id === "adac";
    const quickBtnsHtml = isDocBank
      ? `
          <button type="button" class="btn btn-primary btn-sm" id="btn-bank-detail-overview">${escapeHtml(bank.name)} Übersicht öffnen →</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-bank-detail-docbank-docs">Dokumente (${escapeHtml(String(bank.important_documents ?? 0))}/${escapeHtml(String(bank.total_documents ?? 0))})</button>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-bank-detail-docbank-update">Update</button>
        `
      : `
          <button type="button" class="btn btn-primary btn-sm" id="btn-bank-detail-overview">${escapeHtml(bank.name)} Übersicht öffnen →</button>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-bank-detail-txns">Alle Umsätze</button>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-bank-detail-import">↓ ${escapeHtml(bank.name)}-Import</button>
        `;

    els.banksDetailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount ${balCls}">${escapeHtml(formatMoney(bal, bank.currency || "EUR", false))}</div>
          <div class="detail-counterparty-title">${escapeHtml(bank.name)} · ${escapeHtml(bank.full_name)}</div>
          <div class="subtitle">${bank.account_count} Konto(en) · ${bank.transaction_count} Buchungen</div>
        </div>
        <div>${statusPill}</div>
      </div>

      <div class="detail-section">
        <h3>Schnellaufrufe</h3>
        <div class="btn-row">
          ${quickBtnsHtml}
        </div>
      </div>

      <div class="detail-section">
        <h3>Aktualität &amp; Kennzahlen</h3>
        <div class="kv-grid">
          <div class="kv-key">Letzter Update</div><div class="kv-val">${escapeHtml(formatDateTime(bank.last_updated))} (${escapeHtml(formatAgeHint(bank.age_hours))})</div>
          <div class="kv-key">Letzte Buchung</div><div class="kv-val">${escapeHtml(formatDate(bank.last_booking_date))}</div>
          <div class="kv-key">Konten</div><div class="kv-val">${escapeHtml(String(bank.account_count))}</div>
          <div class="kv-key">Buchungen</div><div class="kv-val">${escapeHtml(String(bank.transaction_count))}</div>
        </div>
      </div>
    `;

    const btnOv = document.getElementById("btn-bank-detail-overview");
    const btnTx = document.getElementById("btn-bank-detail-txns");
    const btnImp = document.getElementById("btn-bank-detail-import");
    const btnDocBankDocs = document.getElementById("btn-bank-detail-docbank-docs");
    const btnDocBankUpd = document.getElementById("btn-bank-detail-docbank-update");
    if (btnOv) btnOv.addEventListener("click", () => switchView(`bank-${bank.id}`));
    if (btnDocBankDocs) btnDocBankDocs.addEventListener("click", () => switchView(`${bank.id}-dokumente`));
    if (btnDocBankUpd) btnDocBankUpd.addEventListener("click", () => switchView(`${bank.id}-update`));
    if (btnTx) {
      btnTx.addEventListener("click", () => {
        setActiveBank(bank.id);
        state.selectedAccountId = null;
        if (els.filterAccount) els.filterAccount.value = "";
        switchView(`${bank.id}-umsaetze`);
        loadTransactions();
      });
    }
    if (btnImp) btnImp.addEventListener("click", () => switchView(`import-${bank.id}`));
  }

  // ---------- View: Bank Übersicht (SSKM / DKB) ----------

  function renderSskmOverview() {
    const meta = getBankMeta(state.activeBank);
    const bank = getBankById(state.activeBank);
    if (!bank || !els.sskmAccountsTableWrap) return;

    const accounts = bank.accounts || [];
    if (els.sskmOverviewTitle) els.sskmOverviewTitle.textContent = `${meta.label} · Übersicht`;
    if (els.sskmOverviewCardTitle) els.sskmOverviewCardTitle.textContent = `${meta.label} Konten & Kontostand`;
    if (els.sskmSumAccountsLabel) els.sskmSumAccountsLabel.textContent = `${meta.label} Konten`;
    if (els.btnSskmCardImport) els.btnSskmCardImport.textContent = `${meta.label}-Import (Live-Browser / CSV)`;
    if (els.btnSskmCardTxns) els.btnSskmCardTxns.textContent = `Alle ${meta.label}-Umsätze anzeigen`;
    els.sskmOverviewSubtitle.textContent = `${bank.full_name} · ${accounts.length} Konto(en) · ${bank.transaction_count} Buchungen`;

    renderFreshnessBanner(els.sskmFreshnessBanner, bank, {
      label: `${meta.label}-Umsätze`,
      actionLabel: `↓ ${meta.label}-Import`,
      onAction: () => switchView(`import-${meta.id}`),
    });

    const bal = Number(bank.total_balance || 0);
    const balCls = bal > 0 ? "amount-pos" : "amount-neg";
    els.sskmOverviewKpis.innerHTML = `
      <div class="kpi-card">
        <span class="kpi-label">Gesamt-Kontostand</span>
        <span class="kpi-value ${balCls}">${escapeHtml(formatMoney(bal, bank.currency || "EUR", false))}</span>
        <span class="kpi-hint">${accounts.length} ${escapeHtml(meta.label)} Konto(en)</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">Letzter Update</span>
        <span class="kpi-value">${escapeHtml(formatDateTime(bank.last_updated))}</span>
        <span class="kpi-hint">Letzte Buchung: ${escapeHtml(formatDate(bank.last_booking_date))}</span>
      </div>
    `;

    els.sskmSumAccounts.textContent = String(accounts.length);
    els.sskmSumTxns.textContent = String(bank.transaction_count || 0);
    els.sskmSumBalance.textContent = formatMoney(bal, bank.currency || "EUR", false);
    els.sskmSumBalance.className = `summary-value ${bal > 0 ? "amount-pos" : bal < 0 ? "amount-neg" : ""}`;

    if (!accounts.length) {
      els.sskmAccountsTableWrap.innerHTML = `<div class="empty-state">Noch keine ${escapeHtml(meta.label)}-Konten vorhanden. Starte einen ${escapeHtml(meta.label)}-Import über die Schnellaufrufe oben.</div>`;
      els.sskmOverviewDetailsBody.innerHTML = `<div class="empty-state">Noch keine ${escapeHtml(meta.label)}-Konten vorhanden.</div>`;
      return;
    }

    const stillExists = accounts.find((a) => a.id === state.selectedOverviewAccountId);
    if (!stillExists) {
      state.selectedOverviewAccountId = accounts[0].id;
    }

    const rowsHtml = accounts
      .map((acc) => {
        const balance = Number(acc.balance || 0);
        const cls = balance > 0 ? "amount-pos" : "amount-neg";
        const selected = acc.id === state.selectedOverviewAccountId ? "selected" : "";
        const subInfo = acc.iban || acc.account_number || acc.id;
        const lastDateSub = acc.last_date ? `Letzte Buchung: ${formatDate(acc.last_date)}` : "Keine Buchungen";
        return `
          <tr class="${selected}" data-overview-acc-id="${escapeHtml(acc.id)}">
            <td>
              <div class="acc-name-main">${escapeHtml(acc.name)}</div>
              <div class="acc-name-sub mono">${escapeHtml(subInfo)}</div>
            </td>
            <td>
              <div class="acc-update-main">${escapeHtml(formatDateTime(acc.last_updated))}</div>
              <div class="acc-update-sub">${escapeHtml(lastDateSub)}</div>
            </td>
            <td class="col-right">
              <div><span class="acc-balance ${cls}">${escapeHtml(formatMoney(balance, acc.currency || "EUR", false))}</span></div>
              <div style="margin-top:4px;">
                <a href="#account-${escapeHtml(acc.id)}" class="account-link-btn" data-open-account="${escapeHtml(acc.id)}">
                  Umsätze →
                </a>
              </div>
            </td>
          </tr>
        `;
      })
      .join("");

    els.sskmAccountsTableWrap.innerHTML = `
      <table class="accounts-table">
        <thead>
          <tr>
            <th>Konto</th>
            <th>Letzter Update</th>
            <th class="col-right">Kontostand</th>
          </tr>
        </thead>
        <tbody>${rowsHtml}</tbody>
      </table>
    `;

    els.sskmAccountsTableWrap.querySelectorAll("tr[data-overview-acc-id]").forEach((row) => {
      row.addEventListener("click", () => {
        const accId = row.getAttribute("data-overview-acc-id");
        state.selectedOverviewAccountId = accId;
        els.sskmAccountsTableWrap.querySelectorAll("tr[data-overview-acc-id]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-overview-acc-id") === accId);
        });
        const acc = accounts.find((a) => a.id === accId);
        if (acc) renderAccountOverviewDetails(acc);
      });
      row.addEventListener("dblclick", () => {
        openAccountTransactions(row.getAttribute("data-overview-acc-id"));
      });
    });

    els.sskmAccountsTableWrap.querySelectorAll("[data-open-account]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        openAccountTransactions(link.getAttribute("data-open-account"));
      });
    });

    const activeAcc = accounts.find((a) => a.id === state.selectedOverviewAccountId);
    if (activeAcc) renderAccountOverviewDetails(activeAcc);
  }

  function renderAccountOverviewDetails(acc) {
    if (!els.sskmOverviewDetailsBody) return;
    const balance = Number(acc.balance || 0);
    const cur = acc.currency || "EUR";
    const balCls = balance > 0 ? "amount-pos" : "amount-neg";

    els.sskmOverviewDetailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount ${balCls}">${escapeHtml(formatMoney(balance, cur, false))}</div>
          <div class="detail-counterparty-title">${escapeHtml(acc.name)}</div>
          <div class="subtitle">${escapeHtml((acc.institution || "").toUpperCase())} · ${escapeHtml(acc.account_type || "")}</div>
        </div>
        <div class="btn-row">
          <button type="button" class="btn btn-primary btn-sm" id="btn-overview-open-acc">Umsätze öffnen →</button>
          <button type="button" class="btn btn-ghost btn-sm" id="btn-overview-edit-acc">✎ Bearbeiten</button>
        </div>
      </div>

      <div class="detail-section">
        <h3>Kontodaten</h3>
        <div class="kv-grid">
          <div class="kv-key">Bezeichnung</div><div class="kv-val">${escapeHtml(acc.name)}</div>
          <div class="kv-key">Bank / Institut</div><div class="kv-val">${escapeHtml((acc.institution || "").toUpperCase())}</div>
          <div class="kv-key">Kontotyp</div><div class="kv-val">${escapeHtml(acc.account_type || "–")}</div>
          <div class="kv-key">IBAN</div><div class="kv-val mono">${escapeHtml(acc.iban || "–")}</div>
          <div class="kv-key">Kontonummer</div><div class="kv-val mono">${escapeHtml(acc.account_number || "–")}</div>
          <div class="kv-key">Währung</div><div class="kv-val">${escapeHtml(cur)}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Stand &amp; Aktivität</h3>
        <div class="kv-grid">
          <div class="kv-key">Letzter Update</div><div class="kv-val">${escapeHtml(formatDateTime(acc.last_updated))}</div>
          <div class="kv-key">Buchungen</div><div class="kv-val">${escapeHtml(String(acc.transaction_count ?? 0))}</div>
          <div class="kv-key">Zeitraum</div><div class="kv-val">${escapeHtml(formatDate(acc.first_date))} – ${escapeHtml(formatDate(acc.last_date))}</div>
          <div class="kv-key">Einnahmen</div><div class="kv-val amount-pos">${escapeHtml(formatMoney(acc.income_total || 0, cur, true))}</div>
          <div class="kv-key">Ausgaben</div><div class="kv-val amount-neg">${escapeHtml(formatMoney(acc.expense_total || 0, cur, false))}</div>
          <div class="kv-key">Kontostand (Saldo)</div><div class="kv-val ${balCls}"><strong>${escapeHtml(formatMoney(balance, cur, false))}</strong></div>
        </div>
      </div>
    `;

    const openBtn = document.getElementById("btn-overview-open-acc");
    const editBtn = document.getElementById("btn-overview-edit-acc");
    if (openBtn) openBtn.addEventListener("click", () => openAccountTransactions(acc.id));
    if (editBtn) editBtn.addEventListener("click", () => openAccountModal(acc.id));
  }

  // ---------- View: Bank Umsätze (SSKM / DKB) ----------

  function openAccountTransactions(accountId) {
    state.selectedAccountId = accountId || null;
    if (els.filterAccount) els.filterAccount.value = accountId || "";
    switchView(`${state.activeBank}-umsaetze`);
    loadTransactions();
  }

  function updateAccountHeader() {
    const meta = getBankMeta(state.activeBank);
    const bank = getBankById(state.activeBank);
    const bankTxns = bank ? bank.transaction_count || 0 : 0;
    if (!state.selectedAccountId) {
      els.accountsViewTitle.textContent = `${meta.label} · Umsätze`;
      els.accountsViewSubtitle.textContent = `Alle ${meta.label}-Konten (${state.accounts.length}) · ${bankTxns} Buchungen gesamt`;
      els.btnEditActiveAccount.hidden = true;
      return;
    }
    const acc = state.accounts.find((a) => a.id === state.selectedAccountId);
    if (acc) {
      els.accountsViewTitle.textContent = `${meta.label} · ${acc.name}`;
      els.accountsViewSubtitle.textContent = `${(acc.institution || "").toUpperCase()} · ${acc.iban || acc.account_number || acc.id}`;
      els.btnEditActiveAccount.hidden = false;
    }
  }

  async function loadTransactions() {
    const meta = getBankMeta(state.activeBank);
    updateAccountHeader();
    setStatus("working", `Lade ${meta.label}-Umsätze …`);
    const params = new URLSearchParams();
    params.set("source", state.activeBank);
    if (state.selectedAccountId) params.set("account_id", state.selectedAccountId);
    if (els.filterQuery.value.trim()) params.set("q", els.filterQuery.value.trim());
    if (els.filterStatus.value) params.set("status", els.filterStatus.value);
    if (els.filterDateFrom.value) params.set("date_from", els.filterDateFrom.value);
    if (els.filterDateTo.value) params.set("date_to", els.filterDateTo.value);
    if (els.filterMinAmount.value !== "") params.set("min_amount", els.filterMinAmount.value);
    if (els.filterMaxAmount.value !== "") params.set("max_amount", els.filterMaxAmount.value);
    params.set("limit", "1000");

    try {
      const data = await apiJson(`/api/transactions?${params.toString()}`);
      state.transactions = data.transactions || [];
      state.summary = data.summary || null;
      renderTransactionList();
      renderSummary();

      if (state.transactions.length > 0) {
        const stillExists = state.transactions.find((t) => t.transaction_id === state.selectedTxnId);
        selectTransaction((stillExists || state.transactions[0]).transaction_id);
      } else {
        state.selectedTxnId = null;
        els.txnDetailsBody.innerHTML = `<div class="empty-state">Keine Umsätze für den aktuellen Filter gefunden.</div>`;
      }
      await loadStatus();
    } catch (err) {
      els.txnList.innerHTML = `<div class="empty-state">Fehler beim Laden: ${escapeHtml(err.message)}</div>`;
      setStatus("error", err.message);
    }
  }

  function renderTransactionList() {
    if (!state.transactions.length) {
      els.txnList.innerHTML = `<div class="empty-state">Keine Umsätze vorhanden.</div>`;
      return;
    }

    const html = state.transactions
      .map((t) => {
        const cp = (t.counterparty && t.counterparty.name) || t.booking_type || "Ohne Gegenpartei";
        const purpose = t.purpose || t.booking_type || "";
        const amount = Number(t.amount || 0);
        const amtCls = amount > 0 ? "amount-pos" : "amount-neg";
        const selected = t.transaction_id === state.selectedTxnId ? "selected" : "";
        const pendingTag =
          t.status === "pending" ? `<div class="txn-status-tag">Vorgemerkt</div>` : "";
        return `
          <div class="txn-row ${selected}" role="option" tabindex="0" data-txn-id="${escapeHtml(t.transaction_id)}">
            <div class="txn-date">${escapeHtml(formatDate(t.booking_date))}</div>
            <div class="txn-main">
              <div class="txn-counterparty">${escapeHtml(cp)}</div>
              <div class="txn-purpose">${escapeHtml(purpose)}</div>
            </div>
            <div class="txn-right">
              <div class="txn-amount ${amtCls}">${escapeHtml(formatMoney(amount, t.currency, true))}</div>
              ${pendingTag}
            </div>
          </div>
        `;
      })
      .join("");

    els.txnList.innerHTML = html;
    els.txnList.querySelectorAll(".txn-row").forEach((row) => {
      row.addEventListener("click", () => selectTransaction(row.getAttribute("data-txn-id")));
      row.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectTransaction(row.getAttribute("data-txn-id"));
        }
      });
    });
  }

  function renderSummary() {
    const s = state.summary || { count: 0, income_total: 0, expense_total: 0, net_total: 0, currency: "EUR" };
    const cur = s.currency || "EUR";
    els.sumCount.textContent = String(s.count ?? 0);
    els.sumIncome.textContent = formatMoney(s.income_total, cur, true);
    els.sumExpense.textContent = formatMoney(s.expense_total, cur, false);
    els.sumNet.textContent = formatMoney(s.net_total, cur, true);
    els.sumNet.className = `summary-value ${Number(s.net_total) > 0 ? "amount-pos" : Number(s.net_total) < 0 ? "amount-neg" : ""}`;
  }

  function selectTransaction(txnId) {
    state.selectedTxnId = txnId;
    els.txnList.querySelectorAll(".txn-row").forEach((row) => {
      row.classList.toggle("selected", row.getAttribute("data-txn-id") === txnId);
    });
    const txn = state.transactions.find((t) => t.transaction_id === txnId);
    if (!txn) return;
    renderTransactionDetails(txn);
  }

  function renderTransactionDetails(t) {
    const cp = t.counterparty || {};
    const refs = t.references || {};
    const imp = t.import_meta || {};
    const acc = state.accounts.find((a) => a.id === t.account_id);
    const amount = Number(t.amount || 0);
    const amtCls = amount > 0 ? "amount-pos" : "amount-neg";
    const statusPill =
      t.status === "pending"
        ? `<span class="pill pill-warn">Vorgemerkt</span>`
        : `<span class="pill pill-ok">Gebucht</span>`;

    els.txnDetailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount ${amtCls}">${escapeHtml(formatMoney(amount, t.currency, true))}</div>
          <div class="detail-counterparty-title">${escapeHtml(cp.name || t.booking_type || "Ohne Gegenpartei")}</div>
          <div class="subtitle">${escapeHtml(t.booking_type || "Buchung")} · ${escapeHtml(formatDate(t.booking_date))}</div>
        </div>
        <div>${statusPill}</div>
      </div>

      <div class="detail-section">
        <h3>Verwendungszweck</h3>
        <div class="purpose-box">${escapeHtml(t.purpose || "–")}</div>
      </div>

      <div class="detail-section">
        <h3>Gegenpartei</h3>
        <div class="kv-grid">
          <div class="kv-key">Name</div><div class="kv-val">${escapeHtml(cp.name || "–")}</div>
          <div class="kv-key">IBAN</div><div class="kv-val mono">${escapeHtml(cp.iban || "–")}</div>
          <div class="kv-key">BIC</div><div class="kv-val mono">${escapeHtml(cp.bic || "–")}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Buchungsdaten</h3>
        <div class="kv-grid">
          <div class="kv-key">Konto</div><div class="kv-val">${escapeHtml(acc ? acc.name : t.account_id)}</div>
          <div class="kv-key">Buchungsdatum</div><div class="kv-val">${escapeHtml(formatDate(t.booking_date))}</div>
          <div class="kv-key">Wertstellung</div><div class="kv-val">${escapeHtml(formatDate(t.value_date))}</div>
          <div class="kv-key">Buchungsart</div><div class="kv-val">${escapeHtml(t.booking_type || "–")}</div>
          <div class="kv-key">Quelle</div><div class="kv-val">${escapeHtml((t.source || "").toUpperCase())}</div>
          <div class="kv-key">Transaktions-ID</div><div class="kv-val mono">${escapeHtml(t.transaction_id)}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>SEPA-Referenzen</h3>
        <div class="kv-grid">
          <div class="kv-key">End-to-End</div><div class="kv-val mono">${escapeHtml(refs.end_to_end || "–")}</div>
          <div class="kv-key">Mandats-ID</div><div class="kv-val mono">${escapeHtml(refs.mandate_id || "–")}</div>
          <div class="kv-key">Gläubiger-ID</div><div class="kv-val mono">${escapeHtml(refs.creditor_id || "–")}</div>
          <div class="kv-key">Sammler-Ref.</div><div class="kv-val mono">${escapeHtml(refs.batch_ref || "–")}</div>
        </div>
      </div>

      <div class="detail-section">
        <h3>Import-Metadaten</h3>
        <div class="kv-grid">
          <div class="kv-key">Quelldatei</div><div class="kv-val mono">${escapeHtml(imp.source_file || "–")}</div>
          <div class="kv-key">Importiert am</div><div class="kv-val mono">${escapeHtml(imp.imported_at || "–")}</div>
          <div class="kv-key">SHA-256</div><div class="kv-val mono">${escapeHtml(imp.source_sha256 || "–")}</div>
        </div>
      </div>

      <details class="detail-section">
        <summary class="script-summary"><h3>Rohdaten (JSON)</h3></summary>
        <pre class="code-block">${escapeHtml(JSON.stringify(t.raw || t, null, 2))}</pre>
      </details>
    `;
  }

  function initFilters() {
    const trigger = () => {
      clearTimeout(state.filterTimer);
      state.filterTimer = setTimeout(() => loadTransactions(), 180);
    };
    if (els.filterAccount) {
      els.filterAccount.addEventListener("change", () => {
        state.selectedAccountId = els.filterAccount.value || null;
        loadTransactions();
      });
    }
    [
      els.filterQuery,
      els.filterStatus,
      els.filterDateFrom,
      els.filterDateTo,
      els.filterMinAmount,
      els.filterMaxAmount,
    ].forEach((el) => {
      el.addEventListener("input", trigger);
      el.addEventListener("change", trigger);
    });

    els.btnFilterReset.addEventListener("click", () => {
      els.filterQuery.value = "";
      if (els.filterAccount) els.filterAccount.value = "";
      state.selectedAccountId = null;
      els.filterStatus.value = "";
      els.filterDateFrom.value = "";
      els.filterDateTo.value = "";
      els.filterMinAmount.value = "";
      els.filterMaxAmount.value = "";
      loadTransactions();
    });
  }

  // ---------- Account Edit Modal ----------

  function openAccountModal(accountId) {
    const acc = state.accounts.find((a) => a.id === accountId);
    if (!acc) return;
    els.editAccountId.value = acc.id;
    els.editAccountName.value = acc.name || "";
    els.editAccountType.value = acc.account_type || "checking";
    els.editAccountIban.value = acc.iban || acc.account_number || "";
    els.accountModal.hidden = false;
    els.editAccountName.focus();
  }

  function closeAccountModal() {
    els.accountModal.hidden = true;
  }

  function initAccountModal() {
    els.btnEditActiveAccount.addEventListener("click", () => {
      if (state.selectedAccountId) openAccountModal(state.selectedAccountId);
    });
    els.btnModalClose.addEventListener("click", closeAccountModal);
    els.btnModalCancel.addEventListener("click", closeAccountModal);
    els.accountModal.addEventListener("click", (e) => {
      if (e.target === els.accountModal) closeAccountModal();
    });

    els.accountEditForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const id = els.editAccountId.value;
      try {
        setStatus("working", "Speichere Konto …");
        await apiJson(`/api/accounts/${encodeURIComponent(id)}`, {
          method: "PUT",
          body: JSON.stringify({
            name: els.editAccountName.value.trim(),
            account_type: els.editAccountType.value,
          }),
        });
        closeAccountModal();
        await loadBanks();
        await loadStatus();
      } catch (err) {
        setStatus("error", `Konto speichern fehlgeschlagen: ${err.message}`);
      }
    });
  }

  // ---------- Import / Bank (SSKM & DKB) ----------

  async function loadImportScript() {
    const bank = state.activeBank;
    try {
      const data = await apiJson(`/api/import/${bank}/script`);
      els.importScriptCode.textContent = data.source || "";
      populateCsvSelect(data.csv_files || []);
    } catch (err) {
      els.importScriptCode.textContent = `Fehler beim Laden: ${err.message}`;
    }
  }

  function populateCsvSelect(files) {
    const meta = getBankMeta(state.activeBank);
    const current = els.directCsvSelect.value;
    const opts = [`<option value="">Neueste ${meta.label}-CSV automatisch wählen</option>`];
    for (const f of files) {
      opts.push(`<option value="${escapeHtml(f.path)}">${escapeHtml(f.name)}</option>`);
    }
    els.directCsvSelect.innerHTML = opts.join("");
    if (current) els.directCsvSelect.value = current;
  }

  async function loadImportState() {
    const bank = state.activeBank;
    try {
      const imp = await apiJson(`/api/import/${bank}/state`);
      applyImportState(imp);
    } catch (err) {
      setStatus("error", `Import-Status Fehler: ${err.message}`);
    }
  }

  function applyImportState(imp) {
    if (!imp) return;
    const prevStatus = state.importState ? state.importState.status : null;
    state.importState = imp;
    if (imp.viewport) state.viewport = imp.viewport;

    const statusLabels = {
      idle: { text: "Bereit", pill: "pill-muted", bar: "ready" },
      starting: { text: "Startet …", pill: "", bar: "working" },
      waiting_login: { text: "Wartet auf Login", pill: "pill-warn", bar: "waiting" },
      navigating: { text: "Navigiert …", pill: "", bar: "working" },
      waiting_tan: { text: "Wartet auf Freigabe", pill: "pill-warn", bar: "waiting" },
      exporting: { text: "Exportiert CSV …", pill: "", bar: "working" },
      importing: { text: "ETL läuft …", pill: "", bar: "working" },
      completed: { text: "Abgeschlossen", pill: "pill-ok", bar: "ready" },
      cancelled: { text: "Abgebrochen", pill: "pill-muted", bar: "ready" },
      error: { text: "Fehler", pill: "pill-err", bar: "error" },
    };
    const meta = statusLabels[imp.status] || statusLabels.idle;

    els.importStatusPill.textContent = meta.text;
    els.importStatusPill.className = `pill ${meta.pill}`;

    els.btnSskmStart.disabled = !imp.can_start;
    els.btnSskmLogout.hidden = !imp.can_logout;
    els.btnSskmCancel.hidden = !imp.can_cancel;

    const delta = imp.delta_info || {};
    if (els.sskmLoadedUntil) {
      if (delta.loaded_until) {
        els.sskmLoadedUntil.textContent = formatDate(delta.loaded_until);
        if (els.sskmLoadedCount) {
          els.sskmLoadedCount.textContent = `(${delta.transaction_count ?? 0} Buchungen)`;
        }
        if (!state.deltaDateDirty && els.optDeltaFrom) {
          els.optDeltaFrom.value = delta.loaded_until;
        }
      } else {
        els.sskmLoadedUntil.textContent = "Noch keine Buchungen";
        if (els.sskmLoadedCount) els.sskmLoadedCount.textContent = "";
      }
    }

    els.importInstructionText.textContent = imp.instruction || "";
    els.importInstructionBox.className = "callout";
    if (imp.status === "waiting_login" || imp.status === "waiting_tan") {
      els.importInstructionBox.classList.add("waiting");
    } else if (imp.status === "error") {
      els.importInstructionBox.classList.add("error");
    } else if (imp.status === "completed") {
      els.importInstructionBox.classList.add("completed");
    }

    const steps = imp.steps || [];
    els.importStepList.innerHTML = steps
      .map((s) => {
        let cls = "";
        let badge = String(s.index + 1);
        if (imp.step_index > s.index || imp.status === "completed") {
          cls = "done";
          badge = "✓";
        } else if (imp.step_index === s.index) {
          cls = "active";
        }
        return `
          <li class="step-item ${cls}">
            <span class="step-num">${badge}</span>
            <div>
              <div class="step-title">${escapeHtml(s.title)}</div>
              <div class="step-desc">${escapeHtml(s.description)}</div>
            </div>
          </li>
        `;
      })
      .join("");

    const logs = imp.logs || [];
    if (!logs.length) {
      els.importLogBox.innerHTML = `<div class="log-empty">Noch keine Einträge.</div>`;
    } else {
      els.importLogBox.innerHTML = logs
        .map(
          (l) =>
            `<div class="log-entry level-${escapeHtml(l.level)}">[${escapeHtml(l.ts)}] ${escapeHtml(l.message)}</div>`
        )
        .join("");
      els.importLogBox.scrollTop = els.importLogBox.scrollHeight;
    }

    renderEtlSummary(imp.etl_result);

    if (imp.current_url) els.browserUrlBar.value = imp.current_url;
    els.browserPlaceholder.hidden = Boolean(imp.browser_active);

    if (isImportView(state.view) || imp.status !== "idle") {
      setStatus(meta.bar, imp.error || imp.instruction || meta.text);
    }

    if (prevStatus !== "completed" && imp.status === "completed") {
      state.deltaDateDirty = false;
      loadBanks();
      loadImportScript();
    }
  }

  function renderEtlSummary(res) {
    if (!res) {
      els.importSummaryCard.hidden = true;
      return;
    }
    els.importSummaryCard.hidden = false;
    els.importEtlMetrics.innerHTML = `
      <div class="metric-box"><span class="metric-label">Zeilen</span><span class="metric-val">${res.total_rows ?? 0}</span></div>
      <div class="metric-box"><span class="metric-label">Neu</span><span class="metric-val amount-pos">${res.inserted ?? 0}</span></div>
      <div class="metric-box"><span class="metric-label">Duplikate</span><span class="metric-val">${res.skipped_duplicate ?? 0}</span></div>
      <div class="metric-box"><span class="metric-label">Vorgemerkt</span><span class="metric-val">${res.skipped_pending ?? 0}</span></div>
    `;
    const mode = res.dry_run ? "Dry-Run · " : "";
    els.importEtlMeta.textContent = `${mode}Datei: ${res.input_file || "–"} · Gesamt im Store: ${res.total_in_store ?? "–"}`;

    const warnings = res.warnings || [];
    if (warnings.length) {
      els.importEtlWarnings.hidden = false;
      els.importEtlWarnings.innerHTML = warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("");
    } else {
      els.importEtlWarnings.hidden = true;
    }
  }

  async function startSskmImport() {
    const meta = getBankMeta(state.activeBank);
    try {
      const keystoreName = els.optKeystoreName ? els.optKeystoreName.value.trim() : "";
      const dateFrom = els.optDeltaFrom ? els.optDeltaFrom.value.trim() : "";
      localStorage.setItem(meta.keystoreStorageKey, keystoreName);
      setStatus("working", `Starte ${meta.label}-Browser-Session …`);
      connectBrowserWebSocket();
      const imp = await apiJson(`/api/import/${meta.id}/start`, {
        method: "POST",
        body: JSON.stringify({
          external_window: els.optExternalWindow.checked,
          include_pending: els.optIncludePending.checked,
          keystore_name: keystoreName || null,
          date_from: dateFrom || null,
        }),
      });
      applyImportState(imp);
    } catch (err) {
      els.importInstructionBox.className = "callout error";
      els.importInstructionText.textContent = err.message;
      setStatus("error", err.message);
    }
  }

  function renderPsd2Status(st) {
    if (!st || !els.psd2Card) return;
    if (els.psd2AppId && document.activeElement !== els.psd2AppId) {
      els.psd2AppId.value = st.application_id || "";
    }
    if (els.psd2RedirectUrl && document.activeElement !== els.psd2RedirectUrl) {
      els.psd2RedirectUrl.value = st.redirect_url || "";
    }
    if (els.psd2AspspName && document.activeElement !== els.psd2AspspName) {
      els.psd2AspspName.value = st.aspsp_name || "";
    }
    if (els.psd2PemStatus) {
      els.psd2PemStatus.textContent = st.has_private_key
        ? "(Key gespeichert)"
        : "(noch nicht hochgeladen)";
    }

    let statusLabel = "Nicht konfiguriert";
    if (st.connected) {
      const until = st.valid_until ? String(st.valid_until).slice(0, 10) : "–";
      statusLabel = `Verbunden · gültig bis ${until}`;
    } else if (st.consent_expired) {
      statusLabel = "Consent abgelaufen – bitte erneuern";
    } else if (st.configured) {
      statusLabel = "Konfiguriert · noch nicht verbunden";
    }
    if (els.psd2StatusText) els.psd2StatusText.textContent = statusLabel;

    if (els.psd2AccountsHint) {
      const accs = Array.isArray(st.accounts) ? st.accounts : [];
      if (accs.length > 0) {
        const list = accs.map((a) => a.iban || a.name || a.uid).join(", ");
        els.psd2AccountsHint.textContent = `${accs.length} Konto/Konten (${list})`;
      } else {
        els.psd2AccountsHint.textContent = "";
      }
    }

    if (els.btnPsd2Connect) els.btnPsd2Connect.disabled = !st.configured;
    if (els.btnPsd2Sync) els.btnPsd2Sync.disabled = !st.connected;
    if (els.psd2SettingsDetails && !st.configured) {
      els.psd2SettingsDetails.open = true;
    }
  }

  async function loadPsd2Status() {
    if (!els.psd2Card) return;
    const bankId = state.activeBank;
    try {
      const st = await apiJson(`/api/import/${bankId}/psd2/status`);
      renderPsd2Status(st);
    } catch (err) {
      if (els.psd2StatusText) els.psd2StatusText.textContent = `Fehler: ${err.message}`;
    }
  }

  async function loadDownloadsCsvInfo() {
    if (!els.downloadsCsvInfo) return;
    const bankId = state.activeBank;
    const meta = getBankMeta(bankId);
    try {
      const data = await apiJson(`/api/import/${bankId}/downloads`);
      const latest = data.latest;
      if (latest) {
        const modified = latest.modified ? String(latest.modified).slice(0, 16).replace("T", " ") : "";
        els.downloadsCsvInfo.textContent = `${latest.name}${modified ? ` (${modified})` : ""}`;
        if (els.btnImportDownloads) els.btnImportDownloads.disabled = false;
      } else {
        els.downloadsCsvInfo.textContent = `Keine passende ${meta.label}-CSV gefunden`;
        if (els.btnImportDownloads) els.btnImportDownloads.disabled = true;
      }
    } catch (err) {
      els.downloadsCsvInfo.textContent = `Fehler: ${err.message}`;
      if (els.btnImportDownloads) els.btnImportDownloads.disabled = true;
    }
  }

  function initPsd2Controls() {
    if (!els.psd2Card) return;

    if (els.btnPsd2Save) {
      els.btnPsd2Save.addEventListener("click", async () => {
        const bankId = state.activeBank;
        const payload = {
          application_id: els.psd2AppId ? els.psd2AppId.value.trim() : "",
          redirect_url: els.psd2RedirectUrl ? els.psd2RedirectUrl.value.trim() : "",
          aspsp_name: els.psd2AspspName ? els.psd2AspspName.value.trim() : "",
        };
        try {
          if (els.psd2PemFile && els.psd2PemFile.files && els.psd2PemFile.files[0]) {
            payload.private_key_pem = await els.psd2PemFile.files[0].text();
          }
          setStatus("working", "Speichere Enable Banking Einstellungen …");
          const st = await apiJson(`/api/import/${bankId}/psd2/config`, {
            method: "PUT",
            body: JSON.stringify(payload),
          });
          if (els.psd2PemFile) els.psd2PemFile.value = "";
          renderPsd2Status(st);
          if (els.psd2SettingsDetails && st.configured) {
            els.psd2SettingsDetails.open = false;
          }
          setStatus("ready", "Enable Banking Einstellungen gespeichert.");
        } catch (err) {
          setStatus("error", err.message);
        }
      });
    }

    if (els.btnPsd2Connect) {
      els.btnPsd2Connect.addEventListener("click", async () => {
        const bankId = state.activeBank;
        const meta = getBankMeta(bankId);
        try {
          setStatus("working", `Starte ${meta.label} PSD2-Freigabe …`);
          const res = await apiJson(`/api/import/${bankId}/psd2/auth`, { method: "POST" });
          if (els.psd2CallbackBox) els.psd2CallbackBox.hidden = false;
          if (els.psd2CallbackUrl) {
            els.psd2CallbackUrl.value = "";
            els.psd2CallbackUrl.focus();
          }
          if (res.auth_url) {
            window.open(res.auth_url, "_blank", "noopener");
          }
          setStatus(
            "waiting",
            `Freigabe für ${meta.label} im Browser-Tab durchführen und danach die Weiterleitungs-URL einfügen.`
          );
        } catch (err) {
          setStatus("error", err.message);
        }
      });
    }

    if (els.btnPsd2Complete) {
      els.btnPsd2Complete.addEventListener("click", async () => {
        const bankId = state.activeBank;
        const meta = getBankMeta(bankId);
        const rawUrl = els.psd2CallbackUrl ? els.psd2CallbackUrl.value.trim() : "";
        if (!rawUrl) {
          setStatus("error", "Bitte die Weiterleitungs-URL (mit ?code=...) einfügen.");
          return;
        }
        try {
          setStatus("working", `Schließe ${meta.label} PSD2-Verbindung ab …`);
          const st = await apiJson(`/api/import/${bankId}/psd2/complete`, {
            method: "POST",
            body: JSON.stringify({ callback_url: rawUrl }),
          });
          renderPsd2Status(st);
          if (els.psd2CallbackBox) els.psd2CallbackBox.hidden = true;
          if (els.psd2CallbackUrl) els.psd2CallbackUrl.value = "";
          setStatus(
            "ready",
            `${meta.label} erfolgreich per PSD2 verbunden (${st.account_count || 0} Konto/Konten).`
          );
        } catch (err) {
          setStatus("error", err.message);
        }
      });
    }

    if (els.btnPsd2Sync) {
      els.btnPsd2Sync.addEventListener("click", async () => {
        const bankId = state.activeBank;
        const meta = getBankMeta(bankId);
        const dateFrom = els.optDeltaFrom ? els.optDeltaFrom.value.trim() : "";
        const includePending = els.optIncludePending ? els.optIncludePending.checked : false;
        const dryRun = els.optPsd2DryRun ? els.optPsd2DryRun.checked : false;
        try {
          els.btnPsd2Sync.disabled = true;
          setStatus("working", `Rufe ${meta.label}-Umsätze per PSD2 API ab …`);
          const resp = await apiJson(`/api/import/${bankId}/psd2/sync`, {
            method: "POST",
            body: JSON.stringify({
              date_from: dateFrom || null,
              include_pending: includePending,
              dry_run: dryRun,
            }),
          });
          if (resp.psd2) renderPsd2Status(resp.psd2);
          if (resp.etl_result) renderEtlSummary(resp.etl_result);
          await loadBanks();
          if (meta.hasBrowserExport) await loadImportState();
          await loadStatus();
          const ins = resp.etl_result?.inserted ?? 0;
          const dup = resp.etl_result?.skipped_duplicate ?? 0;
          setStatus(
            "ready",
            `${meta.label} PSD2-${dryRun ? "Dry-Run" : "Abruf"} fertig: ${ins} neu, ${dup} Duplikate.`
          );
        } catch (err) {
          setStatus("error", err.message);
        } finally {
          loadPsd2Status();
        }
      });
    }
  }

  function initImportControls() {
    if (els.optKeystoreName) {
      const savedKeystore = localStorage.getItem(getBankMeta(state.activeBank).keystoreStorageKey) || "";
      els.optKeystoreName.value = savedKeystore;
      els.optKeystoreName.addEventListener("change", () => {
        localStorage.setItem(
          getBankMeta(state.activeBank).keystoreStorageKey,
          els.optKeystoreName.value.trim()
        );
      });
    }
    if (els.optDeltaFrom) {
      els.optDeltaFrom.addEventListener("input", () => {
        state.deltaDateDirty = true;
      });
      els.optDeltaFrom.addEventListener("change", () => {
        state.deltaDateDirty = true;
      });
    }
    if (els.btnDeltaClear) {
      els.btnDeltaClear.addEventListener("click", () => {
        if (els.optDeltaFrom) els.optDeltaFrom.value = "";
        state.deltaDateDirty = true;
      });
    }

    els.btnSskmStart.addEventListener("click", startSskmImport);
    els.btnPlaceholderStart.addEventListener("click", startSskmImport);
    initPsd2Controls();

    els.btnSskmLogout.addEventListener("click", async () => {
      try {
        const imp = await apiJson(`/api/import/${state.activeBank}/logout`, { method: "POST" });
        applyImportState(imp);
      } catch (err) {
        setStatus("error", err.message);
      }
    });

    els.btnSskmCancel.addEventListener("click", async () => {
      try {
        const imp = await apiJson(`/api/import/${state.activeBank}/cancel`, { method: "POST" });
        applyImportState(imp);
      } catch (err) {
        setStatus("error", err.message);
      }
    });

    els.btnDirectEtl.addEventListener("click", async () => {
      try {
        setStatus("working", "Führe CSV-ETL aus …");
        const payload = {
          input_path: els.directCsvSelect.value || null,
          include_pending: els.directOptPending.checked,
          dry_run: els.directOptDryRun.checked,
        };

        const file = els.directCsvFile.files && els.directCsvFile.files[0];
        if (file) {
          payload.filename = file.name;
          payload.content_base64 = await readFileAsBase64(file);
          payload.input_path = null;
        }

        const resp = await apiJson(`/api/import/${state.activeBank}/etl`, {
          method: "POST",
          body: JSON.stringify(payload),
        });
        renderEtlSummary(resp.etl_result);
        populateCsvSelect(resp.csv_files || []);
        els.directCsvFile.value = "";
        await loadBanks();
        if (getBankMeta(state.activeBank).hasBrowserExport) {
          await loadImportState();
        }
        await loadDownloadsCsvInfo();
        await loadStatus();
      } catch (err) {
        setStatus("error", `CSV-Import fehlgeschlagen: ${err.message}`);
      }
    });

    if (els.btnRefreshDownloads) {
      els.btnRefreshDownloads.addEventListener("click", () => {
        loadDownloadsCsvInfo();
      });
    }

    if (els.btnImportDownloads) {
      els.btnImportDownloads.addEventListener("click", async () => {
        const bankId = state.activeBank;
        const meta = getBankMeta(bankId);
        try {
          els.btnImportDownloads.disabled = true;
          setStatus("working", `Importiere neueste ${meta.label}-CSV aus Downloads …`);
          const resp = await apiJson(`/api/import/${bankId}/downloads/import`, {
            method: "POST",
            body: JSON.stringify({
              include_pending: els.directOptPending ? els.directOptPending.checked : false,
              dry_run: els.directOptDryRun ? els.directOptDryRun.checked : false,
            }),
          });
          if (resp.etl_result) renderEtlSummary(resp.etl_result);
          if (resp.csv_files) updateCsvSelect(resp.csv_files);
          await loadBanks();
          if (meta.hasBrowserExport) await loadImportState();
          await loadDownloadsCsvInfo();
          await loadStatus();
          const ins = resp.etl_result?.inserted ?? 0;
          const dup = resp.etl_result?.skipped_duplicate ?? 0;
          setStatus(
            "ready",
            `${meta.label} Downloads-Import fertig: ${ins} neu, ${dup} Duplikate.`
          );
        } catch (err) {
          setStatus("error", err.message);
          loadDownloadsCsvInfo();
        }
      });
    }
  }

  function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result || "");
        const comma = result.indexOf(",");
        resolve(comma >= 0 ? result.slice(comma + 1) : result);
      };
      reader.onerror = () => reject(new Error("Datei konnte nicht gelesen werden"));
      reader.readAsDataURL(file);
    });
  }

  // ---------- Embedded Live Browser (WebSocket + Canvas) ----------

  function connectBrowserWebSocket() {
    const bank = state.activeBank;
    if (!getBankMeta(bank).hasBrowserExport) {
      return;
    }
    if (
      state.ws &&
      state.wsBank === bank &&
      (state.ws.readyState === WebSocket.OPEN || state.ws.readyState === WebSocket.CONNECTING)
    ) {
      return;
    }
    if (state.ws && state.wsBank !== bank) {
      try {
        state.ws.close();
      } catch {
        // ignore
      }
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/import/${bank}/browser`);
    state.ws = ws;
    state.wsBank = bank;

    ws.onopen = () => {
      els.browserConnPill.textContent = "Verbunden";
      els.browserConnPill.className = "pill pill-ok";
    };

    ws.onclose = () => {
      if (state.ws !== ws) return;
      els.browserConnPill.textContent = "Getrennt";
      els.browserConnPill.className = "pill pill-muted";
      if (isImportView(state.view) && state.activeBank === bank) {
        clearTimeout(state.wsReconnectTimer);
        state.wsReconnectTimer = setTimeout(connectBrowserWebSocket, 2500);
      }
    };

    ws.onmessage = (ev) => {
      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }
      if (msg.type === "state") {
        applyImportState(msg.state);
      } else if (msg.type === "frame" && msg.data) {
        drawBrowserFrame(msg);
      }
    };
  }

  function drawBrowserFrame(msg) {
    const canvas = els.browserCanvas;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    if (msg.width && msg.height) {
      state.viewport = { width: msg.width, height: msg.height };
      if (canvas.width !== msg.width || canvas.height !== msg.height) {
        canvas.width = msg.width;
        canvas.height = msg.height;
      }
    }
    if (msg.url) els.browserUrlBar.value = msg.url;
    els.browserPlaceholder.hidden = true;

    const img = new Image();
    img.onload = () => {
      ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    };
    img.src = `data:image/jpeg;base64,${msg.data}`;
  }

  function sendWs(payload) {
    if (state.ws && state.ws.readyState === WebSocket.OPEN) {
      state.ws.send(JSON.stringify(payload));
    }
  }

  function canvasCoords(e) {
    const rect = els.browserCanvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return { x: 0, y: 0 };
    const x = ((e.clientX - rect.left) / rect.width) * state.viewport.width;
    const y = ((e.clientY - rect.top) / rect.height) * state.viewport.height;
    return { x: Math.round(x), y: Math.round(y) };
  }

  function initBrowserInput() {
    const canvas = els.browserCanvas;
    let lastMove = 0;

    canvas.addEventListener("mousedown", (e) => {
      canvas.focus();
      const { x, y } = canvasCoords(e);
      const button = e.button === 2 ? "right" : e.button === 1 ? "middle" : "left";
      sendWs({ type: "mouse_down", x, y, button, clickCount: e.detail || 1 });
    });

    canvas.addEventListener("mouseup", (e) => {
      const { x, y } = canvasCoords(e);
      const button = e.button === 2 ? "right" : e.button === 1 ? "middle" : "left";
      sendWs({ type: "mouse_up", x, y, button, clickCount: e.detail || 1 });
    });

    canvas.addEventListener("mousemove", (e) => {
      const now = performance.now();
      if (now - lastMove < 40) return;
      lastMove = now;
      const { x, y } = canvasCoords(e);
      sendWs({ type: "mouse_move", x, y });
    });

    canvas.addEventListener(
      "wheel",
      (e) => {
        e.preventDefault();
        const { x, y } = canvasCoords(e);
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

  // ---------- Bootstrap ----------

  async function refreshAll() {
    await loadBanks();
    if (state.view === "banken") {
      renderBanksList();
    } else if (isOverviewView(state.view)) {
      renderSskmOverview();
    } else if (isTxnsView(state.view)) {
      await loadTransactions();
    } else if (isImportView(state.view)) {
      if (getBankMeta(state.activeBank).hasBrowserExport) {
        await loadImportScript();
        await loadImportState();
      }
      await loadPsd2Status();
      await loadDownloadsCsvInfo();
    } else if (state.view === "aerzte" && window.HomeOfficeDocs) {
      await window.HomeOfficeDocs.refresh();
    } else if (
      ["versicherungen-list", "ins-universa", "universa-vertrag", "versicherungen", "import-universa"].includes(
        state.view
      ) &&
      window.HomeOfficeInsurance
    ) {
      await window.HomeOfficeInsurance.refresh();
    } else if (
      ["index-inbox", "index-history", "index-rules"].includes(state.view) &&
      window.HomeOfficeIndexClient
    ) {
      await window.HomeOfficeIndexClient.refresh(state.view);
    }
    await loadStatus();
  }

  async function init() {
    initSplitters();
    initNavTree();
    initFilters();
    initAccountModal();
    initImportControls();
    initBrowserInput();

    els.btnRefreshAll.addEventListener("click", refreshAll);

    await loadBanks();
    switchView("banken");
    await loadStatus();
  }

  init();
})();

/* Home-Office Banking Frontend Logic */

(() => {
  "use strict";

  const state = {
    view: "all-accounts", // "all-accounts" | "accounts" | "import-sskm" | "aerzte"
    accounts: [],
    totalTransactions: 0,
    totalBalance: 0,
    primaryCurrency: "EUR",
    selectedAccountId: null,
    selectedOverviewAccountId: null,
    transactions: [],
    selectedTxnId: null,
    summary: null,
    importState: null,
    viewport: { width: 1280, height: 820 },
    ws: null,
    wsReconnectTimer: null,
    filterTimer: null,
  };

  const els = {
    workspace: document.getElementById("workspace"),
    navAccountsList: document.getElementById("nav-accounts-list"),
    navImportSskm: document.getElementById("nav-import-sskm"),
    navSskmBadge: document.getElementById("nav-sskm-badge"),

    listViewAllAccounts: document.getElementById("list-view-all-accounts"),
    listViewAccounts: document.getElementById("list-view-accounts"),
    listViewImport: document.getElementById("list-view-import"),
    listViewAerzte: document.getElementById("list-view-aerzte"),
    detailsViewAllAccounts: document.getElementById("details-view-all-accounts"),
    detailsViewTransaction: document.getElementById("details-view-transaction"),
    detailsViewBrowser: document.getElementById("details-view-browser"),
    detailsViewAerzte: document.getElementById("details-view-aerzte"),

    allAccountsSubtitle: document.getElementById("all-accounts-subtitle"),
    allAccountsList: document.getElementById("all-accounts-list"),
    allAccountsDetailsBody: document.getElementById("all-accounts-details-body"),
    allAccSumCount: document.getElementById("all-acc-sum-count"),
    allAccSumTxns: document.getElementById("all-acc-sum-txns"),
    allAccSumBalance: document.getElementById("all-acc-sum-balance"),

    accountsViewTitle: document.getElementById("accounts-view-title"),
    accountsViewSubtitle: document.getElementById("accounts-view-subtitle"),
    btnEditActiveAccount: document.getElementById("btn-edit-active-account"),

    filterQuery: document.getElementById("filter-query"),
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

    importStatusPill: document.getElementById("import-status-pill"),
    optExternalWindow: document.getElementById("opt-external-window"),
    optIncludePending: document.getElementById("opt-include-pending"),
    btnSskmStart: document.getElementById("btn-sskm-start"),
    btnSskmContinue: document.getElementById("btn-sskm-continue"),
    btnSskmLogout: document.getElementById("btn-sskm-logout"),
    btnSskmCancel: document.getElementById("btn-sskm-cancel"),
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

    browserCanvas: document.getElementById("browser-canvas"),
    browserPlaceholder: document.getElementById("browser-placeholder"),
    browserUrlBar: document.getElementById("browser-url-bar"),
    browserConnPill: document.getElementById("browser-conn-pill"),
    btnBrowserBack: document.getElementById("btn-browser-back"),
    btnBrowserReload: document.getElementById("btn-browser-reload"),

    statusBadge: document.getElementById("status-badge"),
    statusMessage: document.getElementById("status-message"),
    statusValidation: document.getElementById("status-validation"),
    btnRefreshAll: document.getElementById("btn-refresh-all"),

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
        const onMove = (ev) => {
          const width = Math.max(minPx, Math.min(maxPx, calcWidth(ev)));
          document.documentElement.style.setProperty(cssVar, `${width}px`);
          localStorage.setItem(storageKey, String(Math.round(width)));
        };
        const onUp = () => {
          el.classList.remove("dragging");
          window.removeEventListener("mousemove", onMove);
          window.removeEventListener("mouseup", onUp);
        };
        window.addEventListener("mousemove", onMove);
        window.addEventListener("mouseup", onUp);
      });
    };

    setupDrag("splitter-left", "--nav-width", "banking.navWidth", 170, 420, (ev) => ev.clientX);
    setupDrag("splitter-right", "--list-width", "banking.listWidth", 280, 760, (ev) => {
      const navWidth = document.getElementById("nav-pane").getBoundingClientRect().width;
      return ev.clientX - navWidth - 5;
    });
  }

  // ---------- Navigation ----------

  function initNavTree() {
    document.querySelectorAll("[data-toggle]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const key = btn.getAttribute("data-toggle");
        const target =
          key === "konten"
            ? els.navAccountsList
            : document.getElementById(`nav-group-${key}`);
        if (!target) return;
        const collapsed = btn.classList.toggle("collapsed");
        btn.setAttribute("aria-expanded", String(!collapsed));
        target.classList.toggle("hidden", collapsed);
      });
    });

    els.navImportSskm.addEventListener("click", () => switchView("import-sskm"));
  }

  function renderNavAccounts() {
    const container = els.navAccountsList;
    const rows = [];

    const allActive = state.view === "all-accounts";
    rows.push(`
      <div class="nav-item-row">
        <button type="button" class="nav-item ${allActive ? "active" : ""}" data-account-id="">
          <span class="nav-item-main">
            <span class="nav-dot dot-all"></span>
            <span class="nav-item-text">Alle Konten</span>
          </span>
          <span class="nav-badge">${state.accounts.length}</span>
        </button>
      </div>
    `);

    for (const acc of state.accounts) {
      const isActive = state.view === "accounts" && state.selectedAccountId === acc.id;
      rows.push(`
        <div class="nav-item-row">
          <button type="button" class="nav-item ${isActive ? "active" : ""}" data-account-id="${escapeHtml(acc.id)}" title="${escapeHtml(acc.iban || acc.id)}">
            <span class="nav-item-main">
              <span class="nav-dot"></span>
              <span class="nav-item-text">${escapeHtml(acc.name)}</span>
            </span>
            <span class="nav-badge">${acc.transaction_count ?? 0}</span>
          </button>
          <button type="button" class="nav-edit-btn" data-edit-account="${escapeHtml(acc.id)}" title="Konto umbenennen">✎</button>
        </div>
      `);
    }

    container.innerHTML = rows.join("");

    container.querySelectorAll("[data-account-id]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const accId = btn.getAttribute("data-account-id") || null;
        if (!accId) {
          state.selectedAccountId = null;
          switchView("all-accounts");
          renderAllAccountsPage();
          return;
        }
        openAccountTransactions(accId);
      });
    });

    container.querySelectorAll("[data-edit-account]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        openAccountModal(btn.getAttribute("data-edit-account"));
      });
    });

    els.navImportSskm.classList.toggle("active", state.view === "import-sskm");
  }

  function openAccountTransactions(accountId) {
    state.selectedAccountId = accountId;
    switchView("accounts");
    loadTransactions();
  }

  function switchView(view) {
    state.view = view;
    const isAllAccounts = view === "all-accounts";
    const isAccounts = view === "accounts";
    const isImport = view === "import-sskm";
    const isAerzte = view === "aerzte";

    if (els.listViewAllAccounts) els.listViewAllAccounts.hidden = !isAllAccounts;
    if (els.detailsViewAllAccounts) els.detailsViewAllAccounts.hidden = !isAllAccounts;
    els.listViewAccounts.hidden = !isAccounts;
    els.detailsViewTransaction.hidden = !isAccounts;
    els.listViewImport.hidden = !isImport;
    els.detailsViewBrowser.hidden = !isImport;
    if (els.listViewAerzte) els.listViewAerzte.hidden = !isAerzte;
    if (els.detailsViewAerzte) els.detailsViewAerzte.hidden = !isAerzte;

    renderNavAccounts();
    document.querySelectorAll("[data-aerzte-preset]").forEach((btn) => {
      if (!isAerzte) btn.classList.remove("active");
    });

    if (isAllAccounts) {
      renderAllAccountsPage();
    } else if (isImport) {
      loadImportScript();
      loadImportState();
      connectBrowserWebSocket();
    } else if (isAerzte && window.HomeOfficeDocs) {
      window.HomeOfficeDocs.onActivate();
    }
  }

  window.HomeOfficeShell = {
    switchView,
    setStatus,
    apiJson,
    escapeHtml,
    formatMoney,
    formatDate,
    loadStatus,
  };

  // ---------- Accounts & Transactions ----------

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
      }
    } catch (err) {
      setStatus("error", `Status-Fehler: ${err.message}`);
    }
  }

  async function loadAccounts() {
    const data = await apiJson("/api/accounts");
    state.accounts = data.accounts || [];
    state.totalTransactions = data.total_transactions || 0;
    state.totalBalance = Number(data.total_balance || 0);
    state.primaryCurrency = data.currency || "EUR";
    renderNavAccounts();
    updateAccountHeader();
    renderAllAccountsPage();
  }

  function renderAllAccountsPage() {
    if (!els.allAccountsList) return;
    els.allAccountsSubtitle.textContent = `${state.accounts.length} Konto(en) · ${state.totalTransactions} Buchungen gesamt`;
    els.allAccSumCount.textContent = String(state.accounts.length);
    els.allAccSumTxns.textContent = String(state.totalTransactions);
    els.allAccSumBalance.textContent = formatMoney(state.totalBalance, state.primaryCurrency, false);
    els.allAccSumBalance.className = `summary-value ${state.totalBalance > 0 ? "amount-pos" : state.totalBalance < 0 ? "amount-neg" : ""}`;

    if (!state.accounts.length) {
      els.allAccountsList.innerHTML = `<div class="empty-state">Noch keine Konten vorhanden. Starte einen SSKM-Import, um dein erstes Konto anzulegen.</div>`;
      els.allAccountsDetailsBody.innerHTML = `<div class="empty-state">Keine Konten vorhanden.</div>`;
      return;
    }

    const stillExists = state.accounts.find((a) => a.id === state.selectedOverviewAccountId);
    if (!stillExists) {
      state.selectedOverviewAccountId = state.accounts[0].id;
    }

    const rowsHtml = state.accounts
      .map((acc) => {
        const balance = Number(acc.balance || 0);
        const balCls = balance > 0 ? "amount-pos" : "amount-neg";
        const selected = acc.id === state.selectedOverviewAccountId ? "selected" : "";
        const subInfo = [
          (acc.institution || "").toUpperCase(),
          acc.iban || acc.account_number || acc.id,
        ]
          .filter(Boolean)
          .join(" · ");
        const lastDateSub = acc.last_date ? `Letzte Buchung: ${formatDate(acc.last_date)}` : "Keine Buchungen";
        return `
          <tr class="${selected}" data-overview-acc-id="${escapeHtml(acc.id)}">
            <td>
              <div class="acc-name-main">${escapeHtml(acc.name)}</div>
              <div class="acc-name-sub">${escapeHtml(subInfo)}</div>
            </td>
            <td>
              <div class="acc-update-main">${escapeHtml(formatDateTime(acc.last_updated))}</div>
              <div class="acc-update-sub">${escapeHtml(lastDateSub)}</div>
            </td>
            <td class="col-right">
              <span class="acc-balance ${balCls}">${escapeHtml(formatMoney(balance, acc.currency || "EUR", false))}</span>
            </td>
            <td class="col-right">
              <a href="#account-${escapeHtml(acc.id)}" class="account-link-btn" data-open-account="${escapeHtml(acc.id)}">
                Konto →
              </a>
            </td>
          </tr>
        `;
      })
      .join("");

    els.allAccountsList.innerHTML = `
      <table class="accounts-table">
        <thead>
          <tr>
            <th>Bezeichnung</th>
            <th>Letzter Update</th>
            <th class="col-right">Kontostand</th>
            <th class="col-right">Konto</th>
          </tr>
        </thead>
        <tbody>
          ${rowsHtml}
        </tbody>
      </table>
    `;

    els.allAccountsList.querySelectorAll("tr[data-overview-acc-id]").forEach((row) => {
      row.addEventListener("click", () => {
        const accId = row.getAttribute("data-overview-acc-id");
        state.selectedOverviewAccountId = accId;
        els.allAccountsList.querySelectorAll("tr[data-overview-acc-id]").forEach((r) => {
          r.classList.toggle("selected", r.getAttribute("data-overview-acc-id") === accId);
        });
        const acc = state.accounts.find((a) => a.id === accId);
        if (acc) renderAccountOverviewDetails(acc);
      });
      row.addEventListener("dblclick", () => {
        openAccountTransactions(row.getAttribute("data-overview-acc-id"));
      });
    });

    els.allAccountsList.querySelectorAll("[data-open-account]").forEach((link) => {
      link.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        openAccountTransactions(link.getAttribute("data-open-account"));
      });
    });

    const activeAcc = state.accounts.find((a) => a.id === state.selectedOverviewAccountId);
    if (activeAcc) renderAccountOverviewDetails(activeAcc);
  }

  function renderAccountOverviewDetails(acc) {
    if (!els.allAccountsDetailsBody) return;
    const balance = Number(acc.balance || 0);
    const cur = acc.currency || "EUR";
    const balCls = balance > 0 ? "amount-pos" : "amount-neg";

    els.allAccountsDetailsBody.innerHTML = `
      <div class="detail-hero">
        <div>
          <div class="detail-amount ${balCls}">${escapeHtml(formatMoney(balance, cur, false))}</div>
          <div class="detail-counterparty-title">${escapeHtml(acc.name)}</div>
          <div class="subtitle">${escapeHtml((acc.institution || "").toUpperCase())} · ${escapeHtml(acc.account_type || "")}</div>
        </div>
        <div class="btn-row">
          <button type="button" class="btn btn-primary btn-sm" id="btn-overview-open-acc">Buchungen öffnen →</button>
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

  function updateAccountHeader() {
    if (!state.selectedAccountId) {
      els.accountsViewTitle.textContent = "Alle Konten";
      els.accountsViewSubtitle.textContent = `${state.accounts.length} Konto(en) · ${state.totalTransactions} Buchungen gesamt`;
      els.btnEditActiveAccount.hidden = true;
      return;
    }
    const acc = state.accounts.find((a) => a.id === state.selectedAccountId);
    if (acc) {
      els.accountsViewTitle.textContent = acc.name;
      els.accountsViewSubtitle.textContent = `${(acc.institution || "").toUpperCase()} · ${acc.iban || acc.account_number || acc.id}`;
      els.btnEditActiveAccount.hidden = false;
    }
  }

  async function loadTransactions() {
    updateAccountHeader();
    setStatus("working", "Lade Buchungen …");
    const params = new URLSearchParams();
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
        els.txnDetailsBody.innerHTML = `<div class="empty-state">Keine Buchungen für den aktuellen Filter gefunden.</div>`;
      }
      await loadStatus();
    } catch (err) {
      els.txnList.innerHTML = `<div class="empty-state">Fehler beim Laden: ${escapeHtml(err.message)}</div>`;
      setStatus("error", err.message);
    }
  }

  function renderTransactionList() {
    if (!state.transactions.length) {
      els.txnList.innerHTML = `<div class="empty-state">Keine Buchungen vorhanden.</div>`;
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
        await loadAccounts();
        await loadStatus();
      } catch (err) {
        setStatus("error", `Konto speichern fehlgeschlagen: ${err.message}`);
      }
    });
  }

  // ---------- Import / SSKM ----------

  async function loadImportScript() {
    try {
      const data = await apiJson("/api/import/sskm/script");
      els.importScriptCode.textContent = data.source || "";
      populateCsvSelect(data.csv_files || []);
    } catch (err) {
      els.importScriptCode.textContent = `Fehler beim Laden: ${err.message}`;
    }
  }

  function populateCsvSelect(files) {
    const current = els.directCsvSelect.value;
    const opts = [`<option value="">Neueste SSKM-CSV automatisch wählen</option>`];
    for (const f of files) {
      opts.push(`<option value="${escapeHtml(f.path)}">${escapeHtml(f.name)}</option>`);
    }
    els.directCsvSelect.innerHTML = opts.join("");
    if (current) els.directCsvSelect.value = current;
  }

  async function loadImportState() {
    try {
      const imp = await apiJson("/api/import/sskm/state");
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
    els.navSskmBadge.textContent = meta.text;

    els.btnSskmStart.disabled = !imp.can_start;
    els.btnSskmContinue.hidden = !imp.can_continue;
    els.btnSskmContinue.textContent = imp.continue_label || "Weiter";
    els.btnSskmLogout.hidden = !imp.can_logout;
    els.btnSskmCancel.hidden = !imp.can_cancel;

    els.importInstructionText.textContent = imp.instruction || "";
    els.importInstructionBox.className = "callout";
    if (imp.status === "waiting_login" || imp.status === "waiting_tan") {
      els.importInstructionBox.classList.add("waiting");
    } else if (imp.status === "error") {
      els.importInstructionBox.classList.add("error");
    } else if (imp.status === "completed") {
      els.importInstructionBox.classList.add("completed");
    }

    // Steps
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

    // Logs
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

    // ETL Summary
    renderEtlSummary(imp.etl_result);

    // Browser URL & Placeholder
    if (imp.current_url) els.browserUrlBar.value = imp.current_url;
    els.browserPlaceholder.hidden = Boolean(imp.browser_active);

    if (state.view === "import-sskm" || imp.status !== "idle") {
      setStatus(meta.bar, imp.error || imp.instruction || meta.text);
    }

    // Refresh accounts & transactions right after completion
    if (prevStatus !== "completed" && imp.status === "completed") {
      loadAccounts();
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
    try {
      setStatus("working", "Starte SSKM-Browser-Session …");
      connectBrowserWebSocket();
      const imp = await apiJson("/api/import/sskm/start", {
        method: "POST",
        body: JSON.stringify({
          external_window: els.optExternalWindow.checked,
          include_pending: els.optIncludePending.checked,
        }),
      });
      applyImportState(imp);
    } catch (err) {
      setStatus("error", err.message);
    }
  }

  function initImportControls() {
    els.btnSskmStart.addEventListener("click", startSskmImport);
    els.btnPlaceholderStart.addEventListener("click", startSskmImport);

    els.btnSskmContinue.addEventListener("click", async () => {
      try {
        const imp = await apiJson("/api/import/sskm/continue", { method: "POST" });
        applyImportState(imp);
      } catch (err) {
        setStatus("error", err.message);
      }
    });

    els.btnSskmLogout.addEventListener("click", async () => {
      try {
        const imp = await apiJson("/api/import/sskm/logout", { method: "POST" });
        applyImportState(imp);
      } catch (err) {
        setStatus("error", err.message);
      }
    });

    els.btnSskmCancel.addEventListener("click", async () => {
      try {
        const imp = await apiJson("/api/import/sskm/cancel", { method: "POST" });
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

        const resp = await apiJson("/api/import/sskm/etl", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        renderEtlSummary(resp.etl_result);
        populateCsvSelect(resp.csv_files || []);
        els.directCsvFile.value = "";
        await loadAccounts();
        await loadImportState();
        await loadStatus();
      } catch (err) {
        setStatus("error", `CSV-Import fehlgeschlagen: ${err.message}`);
      }
    });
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
    if (state.ws && (state.ws.readyState === WebSocket.OPEN || state.ws.readyState === WebSocket.CONNECTING)) {
      return;
    }
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${window.location.host}/ws/import/sskm/browser`);
    state.ws = ws;

    ws.onopen = () => {
      els.browserConnPill.textContent = "Verbunden";
      els.browserConnPill.className = "pill pill-ok";
    };

    ws.onclose = () => {
      els.browserConnPill.textContent = "Getrennt";
      els.browserConnPill.className = "pill pill-muted";
      if (state.view === "import-sskm") {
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
    await loadAccounts();
    if (state.view === "all-accounts") {
      renderAllAccountsPage();
    } else if (state.view === "accounts") {
      await loadTransactions();
    } else if (state.view === "import-sskm") {
      await loadImportScript();
      await loadImportState();
    } else if (state.view === "aerzte" && window.HomeOfficeDocs) {
      await window.HomeOfficeDocs.refresh();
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

    await loadAccounts();
    switchView("all-accounts");
    await loadStatus();
  }

  init();
})();

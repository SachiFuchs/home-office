/* Home-Office Aerzte & Dokumente Frontend Logic (4 Kategorien + Abrechnungsstatus + Split PDF) */

(() => {
  "use strict";

  const TYPE_LABELS = {
    invoice: "Rechnung",
    lab_result: "Laborbefund",
    report: "Arztbrief",
    prescription: "Rezept",
    insurance_letter: "Krankenkasse",
    certificate: "Bescheinigung",
    other: "Sonstiges",
  };

  const BILLING_LABELS = {
    not_submitted: "Nicht eingereicht",
    submitted: "Eingereicht",
    reimbursed: "Erstattet",
    partial: "Teilerstattet",
    rejected: "Abgelehnt",
    not_applicable: "N/A",
  };

  const INVOICE_RULE_LABELS = {
    ocr_required: "Scan ohne OCR",
    reconciliation_mismatch: "Summenabweichung",
    missing_invoice_number: "Rechnungsnr. fehlt",
    missing_amount: "Betrag fehlt",
    missing_positions: "Keine Positionen",
    missing_iban: "IBAN fehlt",
    invalid_iban: "IBAN ungültig",
    missing_date: "Datum fehlt",
    payment_reminder: "Mahnung",
    invoice_copy: "Kopie",
    elevated_factor: "Faktor > 2,3x",
    third_party_billing: "Drittabrechnung",
    lab_invoice: "Labor",
    dental_invoice: "Zahnarzt",
    due_date_estimated: "Fälligkeit berechnet",
  };

  const INVOICE_WARN_FLAGS = new Set([
    "ocr_required",
    "reconciliation_mismatch",
    "missing_invoice_number",
    "missing_amount",
    "missing_positions",
    "missing_iban",
    "invalid_iban",
    "missing_date",
    "payment_reminder",
    "invoice_copy",
  ]);

  const GROUP_CONFIG = {
    all: {
      title: "Ärzte · Alle Dokumente",
      docTypes: "",
      showTypeFilter: true,
      typeOptions: [
        ["", "Alle Typen"],
        ["invoice", "Rechnung"],
        ["prescription", "Rezept"],
        ["report", "Arztbrief / Befund"],
        ["lab_result", "Laborbefund"],
        ["insurance_letter", "Krankenkasse / PKV"],
        ["certificate", "Bescheinigung"],
        ["other", "Sonstiges"],
        ["unset", "Nicht klassifiziert"],
      ],
      showPaymentFilter: true,
      showBillingFilter: true,
      emphasizeBilling: true,
    },
    rechnungen: {
      title: "Ärzte · Rechnungen",
      docTypes: "invoice",
      showTypeFilter: false,
      typeOptions: [],
      showPaymentFilter: true,
      showBillingFilter: true,
      emphasizeBilling: true,
    },
    rezepte: {
      title: "Ärzte · Rezepte",
      docTypes: "prescription",
      showTypeFilter: false,
      typeOptions: [],
      showPaymentFilter: false,
      showBillingFilter: true,
      emphasizeBilling: true,
    },
    befunde: {
      title: "Ärzte · Arztbriefe / Labor",
      docTypes: "report,lab_result",
      showTypeFilter: true,
      typeOptions: [
        ["", "Arztbriefe & Labor (alle)"],
        ["report", "Arztbrief / Befund"],
        ["lab_result", "Laborbefund"],
      ],
      showPaymentFilter: false,
      showBillingFilter: false,
      emphasizeBilling: false,
    },
    sonst: {
      title: "Ärzte · Sonst",
      docTypes: "other,certificate,insurance_letter,unset",
      showTypeFilter: true,
      typeOptions: [
        ["", "Alle sonstigen Typen"],
        ["insurance_letter", "Krankenkasse / PKV"],
        ["certificate", "Bescheinigung"],
        ["other", "Sonstiges"],
        ["unset", "Nicht klassifiziert"],
      ],
      showPaymentFilter: false,
      showBillingFilter: false,
      emphasizeBilling: false,
    },
  };

  const docState = {
    group: "rechnungen", // "all" | "rechnungen" | "rezepte" | "befunde" | "sonst"
    documents: [],
    selectedDocId: null,
    config: null,
    filterTimer: null,
  };

  const els = {
    navGroupBtns: () => Array.from(document.querySelectorAll("[data-aerzte-group]")),
    navAllCount: document.getElementById("nav-aerzte-all-count"),
    navRechnungenCount: document.getElementById("nav-aerzte-rechnungen-count"),
    navRezepteCount: document.getElementById("nav-aerzte-rezepte-count"),
    navBefundeCount: document.getElementById("nav-aerzte-befunde-count"),
    navSonstCount: document.getElementById("nav-aerzte-sonst-count"),

    viewTitle: document.getElementById("aerzte-view-title"),
    viewSubtitle: document.getElementById("aerzte-view-subtitle"),
    btnConfig: document.getElementById("btn-aerzte-config"),
    btnReparse: document.getElementById("btn-aerzte-reparse"),
    btnScan: document.getElementById("btn-aerzte-scan"),

    filterQuery: document.getElementById("aerzte-filter-query"),
    filterType: document.getElementById("aerzte-filter-type"),
    filterPayment: document.getElementById("aerzte-filter-payment"),
    filterBilling: document.getElementById("aerzte-filter-billing"),
    filterReview: document.getElementById("aerzte-filter-review"),
    btnFilterReset: document.getElementById("btn-aerzte-filter-reset"),

    docList: document.getElementById("aerzte-doc-list"),
    sumCount: document.getElementById("aerzte-sum-count"),
    sumReview: document.getElementById("aerzte-sum-review"),
    sumOpen: document.getElementById("aerzte-sum-open"),

    detailTitle: document.getElementById("aerzte-detail-title"),
    detailPath: document.getElementById("aerzte-detail-path"),
    openExternal: document.getElementById("aerzte-open-external"),

    splitContainer: document.getElementById("aerzte-split"),
    metaPane: document.getElementById("aerzte-meta-pane"),
    splitHandle: document.getElementById("aerzte-split-handle"),

    metaEmpty: document.getElementById("aerzte-meta-empty"),
    metaForm: document.getElementById("aerzte-meta-form"),
    editId: document.getElementById("doc-edit-id"),
    editType: document.getElementById("doc-edit-type"),
    editDate: document.getElementById("doc-edit-date"),
    editTitle: document.getElementById("doc-edit-title"),
    editIssuer: document.getElementById("doc-edit-issuer"),
    editSpecialty: document.getElementById("doc-edit-specialty"),
    editIssuerAddress: document.getElementById("doc-edit-issuer-address"),
    editIssuerIban: document.getElementById("doc-edit-issuer-iban"),
    editIssuerBic: document.getElementById("doc-edit-issuer-bic"),
    editIssuerBank: document.getElementById("doc-edit-issuer-bank"),
    editIssuerHolder: document.getElementById("doc-edit-issuer-holder"),
    editRecipient: document.getElementById("doc-edit-recipient"),
    sectionBilling: document.getElementById("doc-section-billing"),
    editBillingStatus: document.getElementById("doc-edit-billing-status"),
    editBillingRef: document.getElementById("doc-edit-billing-ref"),
    sectionInvoice: document.getElementById("doc-section-invoice"),
    editInvNumber: document.getElementById("doc-edit-inv-number"),
    editInvPatientNo: document.getElementById("doc-edit-inv-patient-no"),
    editInvDate: document.getElementById("doc-edit-inv-date"),
    editInvAmount: document.getElementById("doc-edit-inv-amount"),
    editInvDue: document.getElementById("doc-edit-inv-due"),
    editInvStatus: document.getElementById("doc-edit-inv-status"),
    editInvDiagnosis: document.getElementById("doc-edit-inv-diagnosis"),
    invPositionsBox: document.getElementById("doc-invoice-positions-box"),
    medicalIndexBox: document.getElementById("doc-medical-index-box"),
    editNotes: document.getElementById("doc-edit-notes"),
    editNeedsReview: document.getElementById("doc-edit-needs-review"),
    editSourcePath: document.getElementById("doc-edit-source-path"),
    saveFeedback: document.getElementById("doc-save-feedback"),

    pdfEmpty: document.getElementById("aerzte-pdf-empty"),
    pdfFrame: document.getElementById("aerzte-pdf-frame"),
    imgPreview: document.getElementById("aerzte-img-preview"),

    cfgModal: document.getElementById("aerzte-config-modal"),
    cfgForm: document.getElementById("aerzte-config-form"),
    cfgSourceRoot: document.getElementById("aerzte-cfg-source-root"),
    btnCfgClose: document.getElementById("btn-aerzte-cfg-close"),
    btnCfgCancel: document.getElementById("btn-aerzte-cfg-cancel"),
  };

  function shell() {
    return window.HomeOfficeShell;
  }

  function updateGroupNav() {
    shell().clearAllNavActive();
    els.navGroupBtns().forEach((btn) => {
      const active = btn.getAttribute("data-aerzte-group") === docState.group;
      btn.classList.toggle("active", active);
    });
  }

  function updateGroupChrome() {
    const cfg = GROUP_CONFIG[docState.group] || GROUP_CONFIG.rechnungen;
    els.viewTitle.textContent = cfg.title;

    els.filterType.hidden = !cfg.showTypeFilter;
    if (cfg.showTypeFilter) {
      els.filterType.innerHTML = cfg.typeOptions
        .map(([val, lbl]) => `<option value="${shell().escapeHtml(val)}">${shell().escapeHtml(lbl)}</option>`)
        .join("");
      els.filterType.value = "";
    } else {
      els.filterType.value = "";
    }

    els.filterPayment.hidden = !cfg.showPaymentFilter;
    if (!cfg.showPaymentFilter) els.filterPayment.value = "";

    els.filterBilling.hidden = !cfg.showBillingFilter;
    if (!cfg.showBillingFilter) els.filterBilling.value = "";
  }

  function resetSplitView() {
    docState.selectedDocId = null;
    els.metaForm.hidden = true;
    els.metaEmpty.hidden = false;
    els.pdfFrame.hidden = true;
    els.pdfFrame.src = "about:blank";
    els.imgPreview.hidden = true;
    els.imgPreview.removeAttribute("src");
    els.pdfEmpty.hidden = false;
    els.pdfEmpty.textContent = "PDF- / Dokument-Vorschau erscheint hier.";
    els.openExternal.hidden = true;
    els.openExternal.href = "#";
    els.detailTitle.textContent = "Dokumentdetails & Vorschau";
    els.detailPath.textContent = "Kein Dokument ausgewählt";
  }

  async function loadConfig() {
    try {
      docState.config = await shell().apiJson("/api/aerzte/config");
      const existsHint = docState.config.exists ? "" : " (Ordner nicht gefunden)";
      els.viewSubtitle.textContent = `Quelle (read-only): ${docState.config.source_root}${existsHint}`;
    } catch (err) {
      els.viewSubtitle.textContent = `Konfiguration nicht lesbar: ${err.message}`;
    }
  }

  function applyGroupBadges(data) {
    const byGroup = data.by_group || {};
    const totalAll = Object.values(data.by_type || {}).reduce((acc, n) => acc + Number(n || 0), 0);
    if (els.navAllCount) els.navAllCount.textContent = String(totalAll);
    if (els.navRechnungenCount) els.navRechnungenCount.textContent = String(byGroup.rechnungen ?? 0);
    if (els.navRezepteCount) els.navRezepteCount.textContent = String(byGroup.rezepte ?? 0);
    if (els.navBefundeCount) els.navBefundeCount.textContent = String(byGroup.befunde ?? 0);
    if (els.navSonstCount) els.navSonstCount.textContent = String(byGroup.sonst ?? 0);
  }

  async function loadStatsBadges() {
    try {
      const data = await shell().apiJson("/api/aerzte/documents?limit=1");
      applyGroupBadges(data);
    } catch {
      // ignore on startup
    }
  }

  async function loadDocuments() {
    const cfg = GROUP_CONFIG[docState.group] || GROUP_CONFIG.rechnungen;
    const params = new URLSearchParams();
    const q = els.filterQuery.value.trim();
    const subType = cfg.showTypeFilter ? els.filterType.value : "";
    const effectiveType = subType || cfg.docTypes;
    const payStatus = cfg.showPaymentFilter ? els.filterPayment.value : "";
    const billStatus = cfg.showBillingFilter ? els.filterBilling.value : "";

    if (q) params.set("q", q);
    if (effectiveType) params.set("doc_type", effectiveType);
    if (payStatus) params.set("payment_status", payStatus);
    if (billStatus) params.set("billing_status", billStatus);
    if (els.filterReview && els.filterReview.checked) params.set("needs_review", "true");

    try {
      const data = await shell().apiJson(`/api/aerzte/documents?${params.toString()}`);
      docState.documents = data.documents || [];
      els.sumCount.textContent = String(data.total ?? docState.documents.length);
      els.sumReview.textContent = String(data.needs_review_count ?? 0);
      els.sumOpen.textContent = shell().formatMoney(data.open_invoices_total || 0, "EUR");
      applyGroupBadges(data);
      renderDocList();
    } catch (err) {
      els.docList.innerHTML = `<div class="empty-state">Fehler: ${shell().escapeHtml(err.message)}</div>`;
    }
  }

  function renderDocList() {
    const { escapeHtml, formatDate, formatMoney } = shell();
    if (!docState.documents.length) {
      els.docList.innerHTML = `<div class="empty-state">Keine Dokumente in dieser Kategorie gefunden. Klicke auf „↻ Scannen“, um den konfigurierten Ordner einzulesen.</div>`;
      return;
    }

    els.docList.innerHTML = docState.documents
      .map((doc) => {
        const selected = doc.doc_id === docState.selectedDocId ? "selected" : "";
        const typeLabel = TYPE_LABELS[doc.doc_type] || "Nicht klassifiziert";
        const issuerName = doc.issuer?.name || doc.source_relpath || "";
        const inv = doc.invoice;
        const amountHtml =
          inv && inv.amount_total !== null && inv.amount_total !== undefined
            ? `<div class="txn-amount amount-neg">${formatMoney(inv.amount_total, inv.currency || "EUR")}</div>`
            : "";
        const payBadge =
          inv && inv.payment_status === "open"
            ? `<span class="pill pill-warn">Zahlung offen</span>`
            : inv && inv.payment_status === "paid"
              ? `<span class="pill pill-ok">Bezahlt</span>`
              : "";
        const billingBadge =
          doc.billing_status && BILLING_LABELS[doc.billing_status]
            ? `<span class="pill pill-billing-${escapeHtml(doc.billing_status)}">${escapeHtml(BILLING_LABELS[doc.billing_status])}</span>`
            : "";
        const reviewBadge = doc.needs_review ? `<span class="pill">Prüfen</span>` : "";
        const medPills =
          Array.isArray(doc.medications) && doc.medications.length
            ? doc.medications
                .slice(0, 3)
                .map((m) => `<span class="pill pill-ok">${escapeHtml(m)}</span>`)
                .join("") +
              (doc.medications.length > 3
                ? `<span class="pill pill-muted">+${doc.medications.length - 3}</span>`
                : "")
            : "";

        return `
          <div class="txn-row ${selected}" role="option" tabindex="0" data-doc-id="${escapeHtml(doc.doc_id)}">
            <div class="txn-date">${escapeHtml(formatDate(doc.doc_date))}</div>
            <div class="txn-main">
              <div class="txn-counterparty">${escapeHtml(doc.title || doc.filename)}</div>
              <div class="txn-purpose">${escapeHtml(issuerName)}</div>
              <div class="doc-item-badges">
                <span class="pill pill-muted">${escapeHtml(typeLabel)}</span>
                ${doc.lab_values_count > 0 ? `<span class="pill pill-ok">${doc.lab_values_count} Laborwerte</span>` : ""}
                ${medPills}
                ${billingBadge}
                ${payBadge}
                ${reviewBadge}
              </div>
            </div>
            <div class="txn-right">${amountHtml}</div>
          </div>
        `;
      })
      .join("");

    els.docList.querySelectorAll("[data-doc-id]").forEach((row) => {
      row.addEventListener("click", () => selectDocument(row.getAttribute("data-doc-id")));
      row.addEventListener("keydown", (e) => {
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          selectDocument(row.getAttribute("data-doc-id"));
        }
      });
    });
  }

  async function selectDocument(docId) {
    docState.selectedDocId = docId;
    renderDocList();
    els.saveFeedback.textContent = "";

    try {
      const resp = await shell().apiJson(`/api/aerzte/documents/${encodeURIComponent(docId)}`);
      populateSplitView(resp.document, resp.file_exists, resp.lab_values || [], resp.prescriptions || []);
    } catch (err) {
      shell().setStatus("error", `Dokument konnte nicht geladen werden: ${err.message}`);
    }
  }

  function updateDetailSectionsForType(docType) {
    const showBilling = !docType || docType === "invoice" || docType === "prescription";
    const showInvoice = !docType || docType === "invoice" || docType === "prescription";
    if (els.sectionBilling) els.sectionBilling.hidden = !showBilling;
    if (els.sectionInvoice) els.sectionInvoice.hidden = !showInvoice;
  }

  function renderInvoicePositions(inv) {
    const box = els.invPositionsBox;
    if (!box) return;
    const positions = Array.isArray(inv && inv.positions) ? inv.positions : [];
    const flags = Array.isArray(inv && inv.rule_flags) ? inv.rule_flags : [];
    if (!positions.length && !flags.length) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    const { escapeHtml, formatDate, formatMoney } = shell();
    const cur = (inv && inv.currency) || "EUR";
    const recBadge = inv && inv.reconciled === true ? `<span class="pill pill-ok">Summen OK ✓</span>` : "";
    const badgesHtml = flags
      .map((f) => `<span class="pill ${INVOICE_WARN_FLAGS.has(f) ? "pill-warn" : "pill-muted"}">${escapeHtml(INVOICE_RULE_LABELS[f] || f)}</span>`)
      .join("");

    const metaParts = [];
    if (inv && inv.positions_sum !== null && inv.positions_sum !== undefined) {
      metaParts.push(`<span>Positionssumme: <strong>${escapeHtml(formatMoney(inv.positions_sum, cur))}</strong></span>`);
    }
    if (inv && inv.material_costs !== null && inv.material_costs !== undefined) {
      metaParts.push(`<span>Material/Auslagen: <strong>${escapeHtml(formatMoney(inv.material_costs, cur))}</strong></span>`);
    }
    if (inv && inv.ordered_by) {
      metaParts.push(`<span>Auftraggeber: <strong>${escapeHtml(inv.ordered_by)}</strong></span>`);
    }

    const posHtml = positions
      .map((p) => {
        const subParts = [];
        if (p.date) subParts.push(formatDate(p.date));
        if (p.region) subParts.push(`Region ${p.region}`);
        if (p.factor !== null && p.factor !== undefined) subParts.push(`Faktor ${String(p.factor).replace(".", ",")}`);
        if (p.quantity && Number(p.quantity) !== 1) subParts.push(`Anz. ${p.quantity}`);
        return `
          <div class="ins-pos-card">
            <div class="ins-pos-head">
              <span class="ins-pos-title">${p.code ? `${escapeHtml(p.code)} · ` : ""}${escapeHtml(p.name || "Position")}</span>
              <span class="ins-pos-sub"><strong>${escapeHtml(formatMoney(p.amount ?? 0, cur))}</strong></span>
            </div>
            <div class="ins-pos-amounts">${escapeHtml(subParts.join(" · "))}</div>
          </div>
        `;
      })
      .join("");

    box.innerHTML = `
      <div class="form-section-title" style="margin:0;">Positionen (${positions.length}) &amp; Regeln</div>
      ${recBadge || badgesHtml ? `<div class="ins-rule-badges">${recBadge}${badgesHtml}</div>` : ""}
      ${metaParts.length ? `<div class="ins-pos-meta-row">${metaParts.join("")}</div>` : ""}
      ${posHtml ? `<div class="ins-pos-list">${posHtml}</div>` : ""}
    `;
    box.hidden = false;
  }

  function renderMedicalIndex(doc, labValues, prescriptions) {
    const box = els.medicalIndexBox;
    if (!box) return;
    const summary = doc && doc.summary ? String(doc.summary).trim() : "";
    const keywords = Array.isArray(doc && doc.keywords) ? doc.keywords : [];
    const labs = Array.isArray(labValues) ? labValues : [];
    const rxList = Array.isArray(prescriptions) ? prescriptions : [];
    const medStrings = Array.isArray(doc && doc.medications) ? doc.medications : [];
    if (!summary && !keywords.length && !labs.length && !rxList.length && !medStrings.length) {
      box.hidden = true;
      box.innerHTML = "";
      return;
    }
    const { escapeHtml, formatDate, formatMoney } = shell();
    const flagPill = (f) => {
      if (f === "high") return `<span class="pill pill-warn">↑ hoch</span>`;
      if (f === "low") return `<span class="pill pill-warn">↓ niedrig</span>`;
      if (f === "abnormal") return `<span class="pill pill-warn">auffällig</span>`;
      if (f === "normal") return `<span class="pill pill-ok">normal</span>`;
      return "";
    };

    const kwHtml = keywords.length
      ? `<div class="ins-rule-badges" style="margin-top:6px;">${keywords
          .map((k) => `<button type="button" class="pill pill-muted" data-kw-search="${escapeHtml(k)}" style="cursor:pointer;border:none;">${escapeHtml(k)}</button>`)
          .join("")}</div>`
      : "";

    const labsHtml = labs.length
      ? `<div style="margin-top:10px;max-height:280px;overflow:auto;">
          <table style="width:100%;border-collapse:collapse;font-size:12px;">
            <thead><tr style="text-align:left;border-bottom:1px solid var(--border);">
              <th style="padding:4px 6px;">Datum</th>
              <th style="padding:4px 6px;">Parameter</th>
              <th style="padding:4px 6px;">Wert</th>
              <th style="padding:4px 6px;">Referenz</th>
              <th style="padding:4px 6px;">Status</th>
            </tr></thead>
            <tbody>${labs
              .map(
                (lv) => `<tr style="border-bottom:1px solid var(--border-subtle, rgba(0,0,0,0.06));">
                  <td style="padding:4px 6px;white-space:nowrap;">${escapeHtml(lv.date ? formatDate(lv.date) : "–")}</td>
                  <td style="padding:4px 6px;font-weight:500;">${escapeHtml(lv.parameter || "")}</td>
                  <td style="padding:4px 6px;white-space:nowrap;"><strong>${escapeHtml(lv.value || "")}</strong>${lv.unit ? ` ${escapeHtml(lv.unit)}` : ""}</td>
                  <td style="padding:4px 6px;color:var(--text-muted);">${escapeHtml(lv.reference_range || "–")}</td>
                  <td style="padding:4px 6px;">${flagPill(lv.flag)}</td>
                </tr>`
              )
              .join("")}</tbody>
          </table>
        </div>`
      : "";

    const rxHtml = rxList.length
      ? `<div style="margin-top:10px;max-height:260px;overflow:auto;">
          <table style="width:100%;border-collapse:collapse;font-size:12px;">
            <thead><tr style="text-align:left;border-bottom:1px solid var(--border);">
              <th style="padding:4px 6px;">Medikament (Packung)</th>
              <th style="padding:4px 6px;">Kategorie</th>
              <th style="padding:4px 6px;">PZN</th>
              <th style="padding:4px 6px;text-align:right;">Preis</th>
            </tr></thead>
            <tbody>${rxList
              .map(
                (rx) => `<tr style="border-bottom:1px solid var(--border-subtle, rgba(0,0,0,0.06));">
                  <td style="padding:4px 6px;font-weight:500;">${escapeHtml(rx.display || rx.medication || "")}${rx.dosage ? `<div style="font-size:11px;color:var(--text-muted);font-weight:400;">${escapeHtml(rx.dosage)}</div>` : ""}</td>
                  <td style="padding:4px 6px;color:var(--text-muted);">${escapeHtml(rx.category || "Medikament")}</td>
                  <td style="padding:4px 6px;color:var(--text-muted);white-space:nowrap;">${escapeHtml(rx.pzn || "–")}</td>
                  <td style="padding:4px 6px;text-align:right;white-space:nowrap;">${rx.price !== null && rx.price !== undefined ? escapeHtml(formatMoney(rx.price, "EUR")) : "–"}</td>
                </tr>`
              )
              .join("")}</tbody>
          </table>
        </div>`
      : "";

    const titleParts = ["Medizinischer Index"];
    if (rxList.length) titleParts.push(`${rxList.length} ${rxList.length === 1 ? "Verordnung" : "Verordnungen"}`);
    if (labs.length) titleParts.push(`${labs.length} Laborwerte`);

    box.innerHTML = `
      <div class="form-section-title" style="margin:0;">${escapeHtml(titleParts.join(" · "))}</div>
      ${summary ? `<p style="margin:6px 0 0;font-size:13px;line-height:1.45;">${escapeHtml(summary)}</p>` : ""}
      ${rxHtml}
      ${kwHtml}
      ${labsHtml}
    `;
    box.querySelectorAll("[data-kw-search]").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (els.filterQuery) {
          els.filterQuery.value = btn.getAttribute("data-kw-search") || "";
          loadDocuments();
        }
      });
    });
    box.hidden = false;
  }

  function populateSplitView(doc, fileExists, labValues = [], prescriptions = []) {
    els.detailTitle.textContent = doc.title || doc.filename || "Dokument";
    els.detailPath.textContent = doc.source_path || "–";

    els.metaEmpty.hidden = true;
    els.metaForm.hidden = false;

    els.editId.value = doc.doc_id || "";
    els.editType.value = doc.doc_type || "";
    els.editDate.value = doc.doc_date || "";
    els.editTitle.value = doc.title || "";
    els.editIssuer.value = doc.issuer?.name || "";
    els.editSpecialty.value = doc.issuer?.specialty || "";
    if (els.editIssuerAddress) els.editIssuerAddress.value = doc.issuer?.address || "";
    if (els.editIssuerIban) els.editIssuerIban.value = doc.issuer?.iban || "";
    if (els.editIssuerBic) els.editIssuerBic.value = doc.issuer?.bic || "";
    if (els.editIssuerBank) els.editIssuerBank.value = doc.issuer?.bank_name || "";
    if (els.editIssuerHolder) els.editIssuerHolder.value = doc.issuer?.account_holder || "";
    els.editRecipient.value = doc.recipient || "";

    els.editBillingStatus.value = doc.billing_status || "";
    els.editBillingRef.value = doc.billing_reference || "";

    const inv = doc.invoice || {};
    els.editInvNumber.value = inv.invoice_number || "";
    if (els.editInvPatientNo) els.editInvPatientNo.value = inv.patient_number || inv.customer_number || "";
    if (els.editInvDate) els.editInvDate.value = inv.invoice_date || "";
    els.editInvAmount.value = inv.amount_total ?? "";
    els.editInvDue.value = inv.due_date || "";
    els.editInvStatus.value = inv.payment_status || "unknown";
    if (els.editInvDiagnosis) els.editInvDiagnosis.value = inv.diagnosis || "";
    renderInvoicePositions(doc.invoice);
    renderMedicalIndex(doc, labValues, prescriptions);

    els.editNotes.value = doc.notes || "";
    els.editNeedsReview.checked = Boolean(doc.needs_review);
    els.editSourcePath.textContent = doc.source_path || "–";

    updateDetailSectionsForType(doc.doc_type || "");

    const fileUrl = `/api/aerzte/documents/${encodeURIComponent(doc.doc_id)}/file`;
    els.openExternal.href = fileUrl;
    els.openExternal.hidden = !fileExists;

    const ext = String(doc.file_extension || "").toLowerCase();
    els.pdfFrame.hidden = true;
    els.imgPreview.hidden = true;
    els.pdfEmpty.hidden = false;

    if (!fileExists) {
      els.pdfEmpty.textContent = `Originaldatei unter "${doc.source_path}" nicht gefunden.`;
      return;
    }

    if (ext === ".pdf") {
      els.pdfFrame.src = `${fileUrl}#view=FitH`;
      els.pdfFrame.hidden = false;
      els.pdfEmpty.hidden = true;
    } else if ([".png", ".jpg", ".jpeg", ".gif", ".webp"].includes(ext)) {
      els.imgPreview.src = fileUrl;
      els.imgPreview.hidden = false;
      els.pdfEmpty.hidden = true;
    } else {
      els.pdfEmpty.textContent = `Vorschau für ${ext || "diesen Dateityp"} nicht im Browser verfügbar – nutze „↗ Original öffnen“.`;
    }
  }

  async function saveMetadata(event) {
    event.preventDefault();
    const docId = els.editId.value;
    if (!docId) return;

    const hasInvoiceData =
      els.editType.value === "invoice" ||
      els.editInvNumber.value.trim() ||
      (els.editInvPatientNo && els.editInvPatientNo.value.trim()) ||
      (els.editInvDate && els.editInvDate.value) ||
      els.editInvAmount.value !== "" ||
      els.editInvDue.value ||
      (els.editInvDiagnosis && els.editInvDiagnosis.value.trim()) ||
      els.editInvStatus.value !== "unknown";

    const hasIssuerData =
      els.editIssuer.value.trim() ||
      (els.editIssuerIban && els.editIssuerIban.value.trim());

    const payload = {
      doc_type: els.editType.value || null,
      doc_date: els.editDate.value || null,
      title: els.editTitle.value.trim() || null,
      issuer: hasIssuerData
        ? {
            name: els.editIssuer.value.trim() || null,
            specialty: els.editSpecialty.value.trim() || null,
            address: els.editIssuerAddress ? els.editIssuerAddress.value.trim() || null : null,
            iban: els.editIssuerIban ? els.editIssuerIban.value.trim() || null : null,
            bic: els.editIssuerBic ? els.editIssuerBic.value.trim() || null : null,
            bank_name: els.editIssuerBank ? els.editIssuerBank.value.trim() || null : null,
            account_holder: els.editIssuerHolder ? els.editIssuerHolder.value.trim() || null : null,
          }
        : null,
      recipient: els.editRecipient.value.trim() || null,
      billing_status: els.editBillingStatus.value || null,
      billing_reference: els.editBillingRef.value.trim() || null,
      notes: els.editNotes.value.trim() || null,
      needs_review: els.editNeedsReview.checked,
      invoice: hasInvoiceData
        ? {
            invoice_number: els.editInvNumber.value.trim() || null,
            patient_number: els.editInvPatientNo ? els.editInvPatientNo.value.trim() || null : null,
            invoice_date: els.editInvDate ? els.editInvDate.value || null : null,
            amount_total: els.editInvAmount.value !== "" ? Number(els.editInvAmount.value) : null,
            due_date: els.editInvDue.value || null,
            payment_status: els.editInvStatus.value || "unknown",
            diagnosis: els.editInvDiagnosis ? els.editInvDiagnosis.value.trim() || null : null,
            currency: "EUR",
          }
        : null,
    };

    try {
      await shell().apiJson(`/api/aerzte/documents/${encodeURIComponent(docId)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      els.saveFeedback.textContent = "Gespeichert ✓";
      await loadDocuments();
      await shell().loadStatus();
    } catch (err) {
      els.saveFeedback.textContent = "";
      shell().setStatus("error", `Speichern fehlgeschlagen: ${err.message}`);
    }
  }

  async function triggerScan(reparse = false) {
    shell().setStatus(
      "working",
      reparse ? "Lese Arztrechnungen deterministisch neu aus (read-only) …" : "Scanne Ärzte-Ordner (read-only) …"
    );
    try {
      const res = await shell().apiJson("/api/aerzte/scan", {
        method: "POST",
        body: JSON.stringify({ reparse }),
      });
      const repHint = res.reparsed ? `, ${res.reparsed} neu ausgelesen` : "";
      shell().setStatus(
        "ready",
        `Scan abgeschlossen: ${res.inserted} neu, ${res.updated} aktualisiert${repHint}, ${res.total_in_store} gesamt`
      );
      await loadDocuments();
      await shell().loadStatus();
    } catch (err) {
      shell().setStatus("error", `Scan fehlgeschlagen: ${err.message}`);
    }
  }

  function initInnerSplitter() {
    if (!els.splitHandle || !els.splitContainer || !els.metaPane) return;

    const storageKey = "aerzte.metaSplitPct";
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

    els.splitHandle.addEventListener("dblclick", () => {
      applySplitPct(50);
      localStorage.removeItem(storageKey);
    });

    let dragging = false;
    els.splitHandle.addEventListener("mousedown", (e) => {
      e.preventDefault();
      dragging = true;
      els.splitHandle.classList.add("dragging");
      document.body.classList.add("resizing-col");
      if (els.pdfFrame) els.pdfFrame.style.pointerEvents = "none";
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const rect = els.splitContainer.getBoundingClientRect();
      if (rect.width <= 0) return;
      const minPx = 240;
      const maxPx = Math.max(minPx, rect.width - 180);
      const width = Math.max(minPx, Math.min(maxPx, e.clientX - rect.left));
      const pct = (width / rect.width) * 100;
      applySplitPct(pct);
      localStorage.setItem(storageKey, pct.toFixed(2));
    });
    window.addEventListener("mouseup", () => {
      if (!dragging) return;
      dragging = false;
      els.splitHandle.classList.remove("dragging");
      document.body.classList.remove("resizing-col");
      if (els.pdfFrame) els.pdfFrame.style.pointerEvents = "";
    });
  }

  function openGroup(groupKey) {
    docState.group = GROUP_CONFIG[groupKey] ? groupKey : "rechnungen";
    resetSplitView();
    updateGroupChrome();
    shell().switchView("aerzte");
    updateGroupNav();
  }

  function init() {
    els.navGroupBtns().forEach((btn) => {
      btn.addEventListener("click", () => {
        openGroup(btn.getAttribute("data-aerzte-group") || "rechnungen");
      });
    });

    els.editType.addEventListener("change", () => updateDetailSectionsForType(els.editType.value));
    els.btnScan.addEventListener("click", () => triggerScan(false));
    if (els.btnReparse) els.btnReparse.addEventListener("click", () => triggerScan(true));
    els.metaForm.addEventListener("submit", saveMetadata);

    const scheduleFilter = () => {
      clearTimeout(docState.filterTimer);
      docState.filterTimer = setTimeout(loadDocuments, 200);
    };
    els.filterQuery.addEventListener("input", scheduleFilter);
    els.filterType.addEventListener("change", loadDocuments);
    els.filterPayment.addEventListener("change", loadDocuments);
    els.filterBilling.addEventListener("change", loadDocuments);
    if (els.filterReview) els.filterReview.addEventListener("change", loadDocuments);
    els.btnFilterReset.addEventListener("click", () => {
      els.filterQuery.value = "";
      els.filterType.value = "";
      els.filterPayment.value = "";
      els.filterBilling.value = "";
      if (els.filterReview) els.filterReview.checked = false;
      loadDocuments();
    });

    const closeCfg = () => {
      els.cfgModal.hidden = true;
    };
    els.btnConfig.addEventListener("click", async () => {
      await loadConfig();
      els.cfgSourceRoot.value = docState.config?.source_root || "";
      els.cfgModal.hidden = false;
    });
    els.btnCfgClose.addEventListener("click", closeCfg);
    els.btnCfgCancel.addEventListener("click", closeCfg);
    els.cfgForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await shell().apiJson("/api/aerzte/config", {
          method: "PUT",
          body: JSON.stringify({ source_root: els.cfgSourceRoot.value.trim() }),
        });
        closeCfg();
        await loadConfig();
        await triggerScan();
      } catch (err) {
        shell().setStatus("error", `Konfiguration fehlgeschlagen: ${err.message}`);
      }
    });

    initInnerSplitter();
    loadStatsBadges();
  }

  window.HomeOfficeDocs = {
    openGroup,
    onActivate: async () => {
      updateGroupNav();
      updateGroupChrome();
      await loadConfig();
      await loadDocuments();
    },
    onDeactivate: () => {
      els.pdfFrame.src = "about:blank";
      els.pdfFrame.hidden = true;
      els.imgPreview.removeAttribute("src");
      els.imgPreview.hidden = true;
    },
    refresh: async () => {
      await loadConfig();
      await loadDocuments();
    },
  };

  init();
})();

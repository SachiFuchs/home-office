/* Home-Office Aerzte & Dokumente Frontend Logic (Split: Metadaten + PDF) */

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

  const docState = {
    preset: "all", // "all" | "open" | "review"
    documents: [],
    selectedDocId: null,
    config: null,
    filterTimer: null,
  };

  const els = {
    navPresetBtns: () => Array.from(document.querySelectorAll("[data-aerzte-preset]")),
    navCount: document.getElementById("nav-aerzte-count"),
    navOpenCount: document.getElementById("nav-aerzte-open-count"),
    navReviewCount: document.getElementById("nav-aerzte-review-count"),

    viewTitle: document.getElementById("aerzte-view-title"),
    viewSubtitle: document.getElementById("aerzte-view-subtitle"),
    btnConfig: document.getElementById("btn-aerzte-config"),
    btnScan: document.getElementById("btn-aerzte-scan"),

    filterQuery: document.getElementById("aerzte-filter-query"),
    filterType: document.getElementById("aerzte-filter-type"),
    filterPayment: document.getElementById("aerzte-filter-payment"),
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
    editRecipient: document.getElementById("doc-edit-recipient"),
    editInvNumber: document.getElementById("doc-edit-inv-number"),
    editInvAmount: document.getElementById("doc-edit-inv-amount"),
    editInvDue: document.getElementById("doc-edit-inv-due"),
    editInvStatus: document.getElementById("doc-edit-inv-status"),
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

  function updatePresetNav() {
    els.navPresetBtns().forEach((btn) => {
      const active = btn.getAttribute("data-aerzte-preset") === docState.preset;
      btn.classList.toggle("active", active);
    });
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

  async function loadStatsBadges() {
    try {
      const data = await shell().apiJson("/api/aerzte/documents?limit=1");
      els.navCount.textContent = String(data.total ?? 0);
      els.navOpenCount.textContent = String(data.open_invoices_count ?? 0);
      els.navReviewCount.textContent = String(data.needs_review_count ?? 0);
    } catch {
      // ignore on startup
    }
  }

  async function loadDocuments() {
    const params = new URLSearchParams();
    const q = els.filterQuery.value.trim();
    const docType = els.filterType.value;
    let payStatus = els.filterPayment.value;

    if (q) params.set("q", q);
    if (docType) params.set("doc_type", docType);
    if (docState.preset === "open" && !payStatus) payStatus = "open";
    if (payStatus) params.set("payment_status", payStatus);
    if (docState.preset === "review") params.set("needs_review", "true");

    try {
      const data = await shell().apiJson(`/api/aerzte/documents?${params.toString()}`);
      docState.documents = data.documents || [];
      els.sumCount.textContent = String(data.total ?? docState.documents.length);
      els.sumReview.textContent = String(data.needs_review_count ?? 0);
      els.sumOpen.textContent = shell().formatMoney(data.open_invoices_total || 0, "EUR");
      renderDocList();
      await loadStatsBadges();
    } catch (err) {
      els.docList.innerHTML = `<div class="empty-state">Fehler: ${shell().escapeHtml(err.message)}</div>`;
    }
  }

  function renderDocList() {
    const { escapeHtml, formatDate, formatMoney } = shell();
    if (!docState.documents.length) {
      els.docList.innerHTML = `<div class="empty-state">Keine Dokumente gefunden. Klicke auf „↻ Scannen“, um den konfigurierten Ordner einzulesen.</div>`;
      return;
    }

    els.docList.innerHTML = docState.documents
      .map((doc) => {
        const active = doc.doc_id === docState.selectedDocId ? "active" : "";
        const typeLabel = TYPE_LABELS[doc.doc_type] || "Nicht klassifiziert";
        const issuerName = doc.issuer?.name || doc.source_relpath || "";
        const inv = doc.invoice;
        const amountHtml =
          inv && inv.amount_total !== null && inv.amount_total !== undefined
            ? `<span class="txn-amount amount-neg">${formatMoney(inv.amount_total, inv.currency || "EUR")}</span>`
            : "";
        const statusBadge =
          inv && inv.payment_status === "open"
            ? `<span class="pill">Offen</span>`
            : inv && inv.payment_status === "paid"
              ? `<span class="pill pill-muted">Bezahlt</span>`
              : "";
        const reviewBadge = doc.needs_review ? `<span class="pill">Prüfen</span>` : "";

        return `
          <button type="button" class="txn-row ${active}" data-doc-id="${escapeHtml(doc.doc_id)}">
            <div class="txn-row-top">
              <span class="txn-counterparty">${escapeHtml(doc.title || doc.filename)}</span>
              ${amountHtml}
            </div>
            <div class="txn-row-mid">
              <span class="txn-purpose">${escapeHtml(issuerName)}</span>
              <span class="txn-date">${formatDate(doc.doc_date)}</span>
            </div>
            <div class="doc-item-badges">
              <span class="pill pill-muted">${escapeHtml(typeLabel)}</span>
              ${statusBadge}
              ${reviewBadge}
            </div>
          </button>
        `;
      })
      .join("");

    els.docList.querySelectorAll("[data-doc-id]").forEach((btn) => {
      btn.addEventListener("click", () => selectDocument(btn.getAttribute("data-doc-id")));
    });
  }

  async function selectDocument(docId) {
    docState.selectedDocId = docId;
    renderDocList();
    els.saveFeedback.textContent = "";

    try {
      const resp = await shell().apiJson(`/api/aerzte/documents/${encodeURIComponent(docId)}`);
      const doc = resp.document;
      populateSplitView(doc, resp.file_exists);
    } catch (err) {
      shell().setStatus("error", `Dokument konnte nicht geladen werden: ${err.message}`);
    }
  }

  function populateSplitView(doc, fileExists) {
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
    els.editRecipient.value = doc.recipient || "";

    const inv = doc.invoice || {};
    els.editInvNumber.value = inv.invoice_number || "";
    els.editInvAmount.value = inv.amount_total ?? "";
    els.editInvDue.value = inv.due_date || "";
    els.editInvStatus.value = inv.payment_status || "unknown";

    els.editNotes.value = doc.notes || "";
    els.editNeedsReview.checked = Boolean(doc.needs_review);
    els.editSourcePath.textContent = doc.source_path || "–";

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
      els.editInvAmount.value !== "" ||
      els.editInvDue.value ||
      els.editInvStatus.value !== "unknown";

    const payload = {
      doc_type: els.editType.value || null,
      doc_date: els.editDate.value || null,
      title: els.editTitle.value.trim() || null,
      issuer: els.editIssuer.value.trim()
        ? {
            name: els.editIssuer.value.trim(),
            specialty: els.editSpecialty.value.trim() || null,
          }
        : null,
      recipient: els.editRecipient.value.trim() || null,
      notes: els.editNotes.value.trim() || null,
      needs_review: els.editNeedsReview.checked,
      invoice: hasInvoiceData
        ? {
            invoice_number: els.editInvNumber.value.trim() || null,
            amount_total: els.editInvAmount.value !== "" ? Number(els.editInvAmount.value) : null,
            due_date: els.editInvDue.value || null,
            payment_status: els.editInvStatus.value || "unknown",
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

  async function triggerScan() {
    shell().setStatus("working", "Scanne Ärzte-Ordner (read-only) …");
    try {
      const res = await shell().apiJson("/api/aerzte/scan", { method: "POST", body: JSON.stringify({}) });
      shell().setStatus(
        "ready",
        `Scan abgeschlossen: ${res.inserted} neu, ${res.updated} aktualisiert, ${res.total_in_store} gesamt`,
      );
      await loadDocuments();
      await shell().loadStatus();
    } catch (err) {
      shell().setStatus("error", `Scan fehlgeschlagen: ${err.message}`);
    }
  }

  function initInnerSplitter() {
    let dragging = false;
    els.splitHandle.addEventListener("mousedown", (e) => {
      e.preventDefault();
      dragging = true;
      els.splitHandle.classList.add("dragging");
      els.pdfFrame.style.pointerEvents = "none";
    });
    window.addEventListener("mousemove", (e) => {
      if (!dragging) return;
      const rect = els.splitContainer.getBoundingClientRect();
      const width = Math.max(260, Math.min(rect.width - 280, e.clientX - rect.left));
      els.metaPane.style.width = `${width}px`;
    });
    window.addEventListener("mouseup", () => {
      if (!dragging) return;
      dragging = false;
      els.splitHandle.classList.remove("dragging");
      els.pdfFrame.style.pointerEvents = "";
    });
  }

  function init() {
    els.navPresetBtns().forEach((btn) => {
      btn.addEventListener("click", () => {
        docState.preset = btn.getAttribute("data-aerzte-preset") || "all";
        const labels = {
          all: "Ärzte · Alle Dokumente",
          open: "Ärzte · Offene Rechnungen",
          review: "Ärzte · Zur Prüfung",
        };
        els.viewTitle.textContent = labels[docState.preset] || "Ärzte & Dokumente";
        shell().switchView("aerzte");
        updatePresetNav();
      });
    });

    els.btnScan.addEventListener("click", triggerScan);
    els.metaForm.addEventListener("submit", saveMetadata);

    const scheduleFilter = () => {
      clearTimeout(docState.filterTimer);
      docState.filterTimer = setTimeout(loadDocuments, 200);
    };
    els.filterQuery.addEventListener("input", scheduleFilter);
    els.filterType.addEventListener("change", loadDocuments);
    els.filterPayment.addEventListener("change", loadDocuments);
    els.btnFilterReset.addEventListener("click", () => {
      els.filterQuery.value = "";
      els.filterType.value = "";
      els.filterPayment.value = "";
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
    onActivate: async () => {
      updatePresetNav();
      await loadConfig();
      await loadDocuments();
    },
    refresh: async () => {
      await loadConfig();
      await loadDocuments();
    },
  };

  init();
})();

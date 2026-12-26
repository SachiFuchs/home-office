/* Home-Office Index Client (Scanner-Ablage) Frontend Logic */

(() => {
  "use strict";

  const shell = () => window.HomeOfficeShell;
  const $ = (id) => document.getElementById(id);

  const state = {
    config: null,
    configDefaults: {},
    folderTree: [],
    folderPaths: [],
    catalog: {},
    inboxFiles: [],
    selectedFilename: null,
    currentAnalysis: null,
    currentAiSuggestion: null,
    currentLineItems: [],
    currentParserUsed: "generic_local",
    historyItems: [],
    selectedHistoryId: null,
    rules: [],
    selectedRuleId: null,
    activePreviewTab: "pdf",
  };

  function setFeedback(el, msg, isErr = false) {
    if (!el) return;
    el.textContent = msg || "";
    el.style.color = isErr ? "var(--err)" : "var(--ok)";
  }

  function formatBytes(bytes) {
    if (!bytes && bytes !== 0) return "";
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  }

  // ---------- Folder Tree & Cascading 4-Level Dropdowns ----------

  async function loadConfigAndFolders() {
    const [cfgResp, fldResp] = await Promise.all([
      shell().apiJson("/api/index/config"),
      shell().apiJson("/api/index/folders"),
    ]);
    state.config = cfgResp.config || {};
    state.configDefaults = cfgResp.defaults || {};
    state.folderTree = fldResp.tree || [];
    state.folderPaths = fldResp.paths || [];
    const sub = $("idx-inbox-subtitle");
    if (sub) sub.textContent = state.config.scan_root || "";
    const sumFolders = $("idx-sum-folders");
    if (sumFolders) sumFolders.textContent = String(state.folderPaths.length);
    const optBackup = $("idx-opt-backup");
    if (optBackup) optBackup.checked = Boolean(state.config.backup_enabled ?? true);
  }

  function findChildrenAt(levels) {
    let nodes = state.folderTree;
    for (const seg of levels) {
      if (!seg) return [];
      const found = nodes.find((n) => n.name.toLowerCase() === seg.toLowerCase());
      if (!found) return [];
      nodes = found.children || [];
    }
    return nodes;
  }

  function fillLevelSelect(selectEl, options, selectedVal) {
    if (!selectEl) return;
    const esc = shell().escapeHtml;
    const names = options.map((n) => n.name);
    let matched = "";
    if (selectedVal) {
      const exact = names.find((n) => n.toLowerCase() === selectedVal.toLowerCase());
      matched = exact || selectedVal;
      if (!exact) names.unshift(selectedVal);
    }
    selectEl.innerHTML =
      `<option value="">– (keine) –</option>` +
      names.map((n) => `<option value="${esc(n)}"${n === matched ? " selected" : ""}>${esc(n)}</option>`).join("");
    selectEl.disabled = names.length === 0 && !selectedVal;
  }

  function syncFolderDropdowns(levels) {
    const [l1 = "", l2 = "", l3 = "", l4 = ""] = levels || [];
    fillLevelSelect($("idx-lvl-1"), state.folderTree, l1);
    const actualL1 = $("idx-lvl-1")?.value || "";
    const c1 = actualL1 ? findChildrenAt([actualL1]) : [];
    fillLevelSelect($("idx-lvl-2"), c1, l2);
    const actualL2 = $("idx-lvl-2")?.value || "";
    const c2 = actualL1 && actualL2 ? findChildrenAt([actualL1, actualL2]) : [];
    fillLevelSelect($("idx-lvl-3"), c2, l3);
    const actualL3 = $("idx-lvl-3")?.value || "";
    const c3 = actualL1 && actualL2 && actualL3 ? findChildrenAt([actualL1, actualL2, actualL3]) : [];
    fillLevelSelect($("idx-lvl-4"), c3, l4);
    syncCatalogDatalists();
    updateTargetPreview();
  }

  function getSelectedLevels() {
    return ["idx-lvl-1", "idx-lvl-2", "idx-lvl-3", "idx-lvl-4"]
      .map((id) => ($(id)?.value || "").trim())
      .filter(Boolean);
  }

  function syncCatalogDatalists() {
    const rel = getSelectedLevels().join("/");
    const entry = state.catalog[rel] || { doc_names: [], doc_sub_names: [] };
    const esc = shell().escapeHtml;
    const dl1 = $("idx-datalist-docname");
    const dl2 = $("idx-datalist-docsubname");
    if (dl1) dl1.innerHTML = (entry.doc_names || []).map((v) => `<option value="${esc(v)}"></option>`).join("");
    if (dl2) dl2.innerHTML = (entry.doc_sub_names || []).map((v) => `<option value="${esc(v)}"></option>`).join("");
  }

  function updateTargetPreview() {
    const levels = getSelectedLevels();
    const dateVal = ($("idx-doc-date")?.value || "").trim();
    const docName = ($("idx-doc-name")?.value || "").trim();
    const docSub = ($("idx-doc-subname")?.value || "").trim();
    const parts = [dateVal, docName, docSub].filter(Boolean);
    const filename = parts.length ? `${parts.join("-")}.pdf` : "(Dateiname fehlt)";
    const root = (state.config?.target_root || "D:\\Users\\Sachindra\\Documents").replace(/[\\/]+$/, "");
    const dir = levels.length ? `${root}\\${levels.join("\\")}\\` : `${root}\\`;

    const prev = $("idx-target-preview");
    if (prev) prev.textContent = dir + filename;

    const pill = $("idx-target-status-pill");
    const ready = levels.length > 0 && parts.length > 0;
    if (pill) {
      const autoNote =
        levels[0]?.toLowerCase() === "aerzte"
          ? " · Auto-Sync Ärzte"
          : levels[0]?.toLowerCase() === "versicherungen" && levels[1]?.toLowerCase() === "universa"
            ? " · Auto-Sync uniVersa"
            : "";
      pill.textContent = ready ? `Bereit (Ebene ${levels.length})${autoNote}` : "Ordner & Name wählen";
      pill.className = ready ? "pill pill-ok" : "pill pill-warn";
    }
    const execBtn = $("btn-idx-execute");
    if (execBtn) execBtn.disabled = !ready || !state.selectedFilename;
  }

  // ---------- Inbox Loading & Document Analysis ----------

  async function loadInbox(autoSelectFirst = true) {
    await loadConfigAndFolders();
    const resp = await shell().apiJson("/api/index/inbox");
    state.inboxFiles = resp.files || [];
    const sumOpen = $("idx-sum-open");
    if (sumOpen) sumOpen.textContent = String(state.inboxFiles.length);
    const badgeTotal = $("nav-index-total-count");
    const badgeInbox = $("nav-index-inbox-count");
    if (badgeTotal) badgeTotal.textContent = String(state.inboxFiles.length);
    if (badgeInbox) badgeInbox.textContent = String(state.inboxFiles.length);
    renderInboxList();

    if (state.selectedFilename && !state.inboxFiles.some((f) => f.filename === state.selectedFilename)) {
      state.selectedFilename = null;
    }
    if (!state.selectedFilename && autoSelectFirst && state.inboxFiles.length > 0) {
      await selectInboxFile(state.inboxFiles[0].filename);
    } else if (state.inboxFiles.length === 0) {
      clearInboxDetail();
    }
  }

  function renderInboxList() {
    const wrap = $("idx-inbox-list");
    if (!wrap) return;
    const q = ($("idx-inbox-search")?.value || "").trim().toLowerCase();
    const filtered = state.inboxFiles.filter((f) => !q || f.filename.toLowerCase().includes(q));
    if (!filtered.length) {
      wrap.innerHTML = `<div class="empty-state">${state.inboxFiles.length ? "Kein Treffer für diesen Filter." : "Posteingang ist leer — alle Scans sind abgelegt!"}</div>`;
      return;
    }
    const esc = shell().escapeHtml;
    wrap.innerHTML = filtered
      .map((f) => {
        const active = f.filename === state.selectedFilename ? " active" : "";
        return `
          <button type="button" class="idx-list-row${active}" data-idx-file="${esc(f.filename)}">
            <div class="idx-list-row-top">
              <span class="idx-list-name">${esc(f.filename)}</span>
              <span class="subtitle">${formatBytes(f.size)}</span>
            </div>
            <div class="idx-list-sub">${shell().formatDateTime(f.modified_at)}</div>
          </button>
        `;
      })
      .join("");
    wrap.querySelectorAll("[data-idx-file]").forEach((btn) => {
      btn.addEventListener("click", () => selectInboxFile(btn.getAttribute("data-idx-file")));
    });
  }

  function clearInboxDetail() {
    state.selectedFilename = null;
    state.currentAnalysis = null;
    state.currentAiSuggestion = null;
    $("idx-detail-filename").textContent = "Posteingang leer";
    $("idx-detail-meta").textContent = "Keine offenen PDFs im Scan-Ordner.";
    $("idx-match-pill").hidden = true;
    $("idx-open-external").hidden = true;
    $("idx-form-empty").hidden = false;
    $("idx-index-form").hidden = true;
    $("idx-pdf-empty").hidden = false;
    $("idx-pdf-frame").hidden = true;
    $("idx-pdf-frame").src = "about:blank";
    $("idx-text-view").hidden = true;
  }

  async function selectInboxFile(filename) {
    if (!filename) return;
    state.selectedFilename = filename;
    state.currentAiSuggestion = null;
    renderInboxList();
    setFeedback($("idx-action-feedback"), "");
    $("idx-ai-card").hidden = true;
    $("idx-detail-filename").textContent = filename;
    $("idx-detail-meta").textContent = "Analysiere PDF …";

    const fileUrl = `/api/index/inbox/${encodeURIComponent(filename)}/file`;
    $("idx-open-external").href = fileUrl;
    $("idx-open-external").hidden = false;
    $("idx-pdf-empty").hidden = true;
    $("idx-pdf-frame").src = fileUrl;
    setPreviewTab(state.activePreviewTab);

    try {
      const data = await shell().apiJson(`/api/index/inbox/${encodeURIComponent(filename)}/analyze`);
      state.currentAnalysis = data;
      state.catalog = data.catalog || {};
      populateFormFromAnalysis(data);
      if (data.ocr_result?.status === "converted") {
        setFeedback(
          $("idx-action-feedback"),
          `✓ Automatisches OCR durchgeführt (${data.ocr_result.words_inserted || 0} Wörter erkannt, PDF konvertiert).`
        );
        // Reload iframe so browser shows the newly searchable PDF
        $("idx-pdf-frame").src = `${fileUrl}?ocr=${Date.now()}`;
      }
    } catch (err) {
      shell().setStatus("error", `Analyse fehlgeschlagen: ${err.message}`);
    }
  }

  function populateFormFromAnalysis(data) {
    $("idx-form-empty").hidden = true;
    $("idx-index-form").hidden = false;
    const textLen = (data.text || "").length;
    $("idx-detail-meta").textContent =
      `${data.page_count} Seite(n) · ${formatBytes(data.file_size)} · ${data.has_text_layer ? `OCR-Text: ${textLen} Zeichen` : "⚠ Kein OCR-Text im PDF"}`;
    $("idx-ocr-badge").textContent = data.has_text_layer ? `${textLen} Zeichen` : "Kein OCR-Text";
    $("idx-text-view").textContent = data.text || "(Kein extrahierbarer Text im PDF)";

    const prop = data.proposal || {};
    const pill = $("idx-match-pill");
    pill.hidden = false;
    pill.textContent = prop.label || "Kein lokaler Treffer";
    pill.className =
      prop.source === "rule" ? "pill pill-ok" : prop.source === "similarity" ? "pill pill-warn" : "pill pill-muted";

    $("idx-proposal-hint").textContent =
      prop.source === "rule"
        ? `Regel erkannt (${Math.round((prop.confidence || 0) * 100)} %). KI-Vorschlag steht jederzeit zusätzlich zum Vergleich bereit.`
        : prop.source === "similarity"
          ? `Ähnlichkeits-Vorschlag aus dem Verlauf (${Math.round((prop.confidence || 0) * 100)} %). Mit „★ Als Regel lernen“ dauerhaft speichern.`
          : "Keine lokale Regel hat gegriffen — Zielordner wählen oder „✦ KI-Vorschlag“ abrufen.";

    syncFolderDropdowns(prop.target_levels || []);
    $("idx-doc-date").value = prop.doc_date || data.default_date || "";
    $("idx-doc-name").value = prop.doc_name || "";
    $("idx-doc-subname").value = prop.doc_sub_name || "";
    $("idx-tags").value = (prop.tags || []).join(", ");
    $("idx-notes").value = "";

    const chips = $("idx-date-chips");
    const esc = shell().escapeHtml;
    chips.innerHTML = (data.dates || [])
      .map((d) => `<button type="button" class="idx-chip-btn" data-iso="${esc(d.iso)}">${esc(d.display)}</button>`)
      .join("");
    chips.querySelectorAll("[data-iso]").forEach((b) => {
      b.addEventListener("click", () => {
        $("idx-doc-date").value = b.getAttribute("data-iso");
        updateTargetPreview();
      });
    });
    populateExtractedMetadata(data.extracted_metadata || {});
    updateTargetPreview();
  }

  function populateExtractedMetadata(meta) {
    state.currentParserUsed = meta.parser_used || "generic_local";
    state.currentLineItems = Array.isArray(meta.line_items) ? meta.line_items.map((it) => ({ ...it })) : [];
    $("idx-meta-category").value = meta.doc_category || "other";
    $("idx-meta-sender").value = meta.sender || "";
    $("idx-meta-invno").value = meta.invoice_number || "";
    $("idx-meta-custno").value = meta.customer_number || "";
    $("idx-meta-amount").value = meta.amount_total != null ? String(meta.amount_total) : "";
    $("idx-meta-due").value = meta.due_date || "";
    $("idx-meta-iban").value = meta.iban || "";
    renderLineItems();

    const summaryParts = [];
    if (meta.invoice_number) summaryParts.push(`Nr. ${meta.invoice_number}`);
    if (meta.amount_total != null) summaryParts.push(`${Number(meta.amount_total).toFixed(2)} €`);
    if (state.currentLineItems.length) summaryParts.push(`${state.currentLineItems.length} Pos.`);
    const badge = $("idx-meta-badge");
    if (badge) {
      badge.textContent = summaryParts.length ? summaryParts.join(" · ") : "Keine Details";
      badge.className = summaryParts.length ? "pill pill-ok" : "pill pill-muted";
    }
    const sec = $("idx-meta-section");
    if (sec) sec.open = summaryParts.length > 0;
  }

  function renderLineItems() {
    const wrap = $("idx-items-wrap");
    const cnt = $("idx-items-count");
    if (cnt) cnt.textContent = String(state.currentLineItems.length);
    if (!wrap) return;
    if (!state.currentLineItems.length) {
      wrap.innerHTML = `<div class="subtitle">Keine Positionen erkannt (optional über „+ Position“ oder „✦ KI-Vorschlag“ ergänzen).</div>`;
      return;
    }
    const esc = shell().escapeHtml;
    wrap.innerHTML = state.currentLineItems
      .map(
        (it, i) => `
          <div class="idx-item-row" data-item-idx="${i}">
            <input type="text" data-field="description" value="${esc(it.description || "")}" placeholder="Beschreibung" />
            <input type="number" step="0.01" data-field="quantity" value="${it.quantity ?? 1}" placeholder="Anz." />
            <input type="number" step="0.01" data-field="total" value="${it.total ?? ""}" placeholder="€" />
            <button type="button" class="btn btn-ghost btn-xs" data-del-item="${i}" title="Entfernen">✕</button>
          </div>
        `
      )
      .join("");
    wrap.querySelectorAll(".idx-item-row input").forEach((inp) => {
      inp.addEventListener("input", () => {
        const row = inp.closest(".idx-item-row");
        const idx = Number(row.getAttribute("data-item-idx"));
        const field = inp.getAttribute("data-field");
        if (field === "description") state.currentLineItems[idx].description = inp.value;
        else state.currentLineItems[idx][field] = inp.value === "" ? null : Number(inp.value);
      });
    });
    wrap.querySelectorAll("[data-del-item]").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.currentLineItems.splice(Number(btn.getAttribute("data-del-item")), 1);
        renderLineItems();
      });
    });
  }

  function collectExtractedMetadata() {
    const amtRaw = ($("idx-meta-amount")?.value || "").trim();
    return {
      parser_used: state.currentParserUsed,
      doc_category: $("idx-meta-category")?.value || "other",
      sender: ($("idx-meta-sender")?.value || "").trim() || null,
      invoice_number: ($("idx-meta-invno")?.value || "").trim() || null,
      customer_number: ($("idx-meta-custno")?.value || "").trim() || null,
      amount_total: amtRaw !== "" ? Number(amtRaw) : null,
      currency: "EUR",
      due_date: ($("idx-meta-due")?.value || "").trim() || null,
      iban: ($("idx-meta-iban")?.value || "").trim() || null,
      line_items: state.currentLineItems.filter((it) => (it.description || "").trim() || it.total != null),
    };
  }

  function setPreviewTab(tab) {
    state.activePreviewTab = tab;
    document.querySelectorAll(".idx-prev-tab").forEach((btn) => {
      const active = btn.getAttribute("data-idx-tab") === tab;
      btn.className = active ? "btn btn-primary btn-xs idx-prev-tab" : "btn btn-ghost btn-xs idx-prev-tab";
    });
    if (!state.selectedFilename) return;
    $("idx-pdf-frame").hidden = tab !== "pdf";
    $("idx-text-view").hidden = tab !== "text";
  }

  // ---------- Always-Available AI Suggestion ----------

  async function requestAiSuggestion(forceRefresh = false) {
    if (!state.selectedFilename) return;
    const card = $("idx-ai-card");
    card.hidden = false;
    $("idx-ai-title").textContent = "✦ KI-Vorschlag wird geladen …";
    $("idx-ai-confidence").textContent = "…";
    $("idx-ai-body").textContent = "Analysiere Dokumentinhalt, alle Zielordner und bisherige Beispiele …";
    $("idx-ai-stats").hidden = true;
    $("idx-ai-teach-box").hidden = true;
    $("btn-idx-ai-adopt").hidden = true;
    $("btn-idx-ai-teach").hidden = true;
    $("btn-idx-ai-refresh").hidden = true;

    try {
      const resp = await shell().apiJson(
        `/api/index/inbox/${encodeURIComponent(state.selectedFilename)}/ai-suggest`,
        { method: "POST", body: JSON.stringify({ force_refresh: forceRefresh }) }
      );
      if (!resp.ok || !resp.suggestion) {
        $("idx-ai-title").textContent = "✦ KI-Vorschlag (Einrichtung nötig)";
        $("idx-ai-confidence").textContent = resp.model || "–";
        $("idx-ai-body").textContent = resp.message || "Kein KI-Vorschlag verfügbar.";
        state.currentAiSuggestion = null;
        return;
      }
      const s = resp.suggestion;
      state.currentAiSuggestion = s;
      const esc = shell().escapeHtml;
      $("idx-ai-title").textContent = `✦ KI-Vorschlag (${resp.model || "Gemini"}${resp.cached ? " · Cache" : ""})`;
      $("idx-ai-confidence").textContent = `${Math.round((s.confidence || 0) * 100)} %`;
      $("idx-ai-body").innerHTML = `
        <div><strong>Zielordner:</strong> <code>${esc(s.target_relpath || "–")}</code></div>
        <div><strong>Datum / Name:</strong> ${esc(s.doc_date || "–")} · ${esc(s.doc_name || "–")}${s.doc_sub_name ? " – " + esc(s.doc_sub_name) : ""}</div>
        <div><strong>Begründung:</strong> ${esc(s.reason || "")}</div>
      `;
      const st = resp.learning_stats;
      if (st) {
        $("idx-ai-stats").textContent =
          `Kontext: ${st.folders_count || 0} Ordner · ${st.notes_count || 0} KI-Hinweise · ${st.corrections_count || 0} Korrekturen · ${st.similar_count || 0} ähnliche Doks`;
        $("idx-ai-stats").hidden = false;
      }
      $("btn-idx-ai-adopt").hidden = false;
      $("btn-idx-ai-teach").hidden = false;
      $("btn-idx-ai-refresh").hidden = false;
    } catch (err) {
      $("idx-ai-title").textContent = "✦ KI-Vorschlag Fehler";
      $("idx-ai-body").textContent = err.message;
    }
  }

  function openAiTeachBox() {
    const s = state.currentAiSuggestion || {};
    const curFolder = getSelectedLevels().join("/");
    const aiFolder = s.target_relpath || "";
    const sender =
      ($("idx-meta-sender")?.value || "").trim() ||
      s.extracted_metadata?.sender ||
      state.currentAnalysis?.extracted_metadata?.sender ||
      "";
    const docName = ($("idx-doc-name")?.value || "").trim() || s.doc_name || "";
    let draft = "";
    if (curFolder && curFolder !== aiFolder) {
      draft = sender
        ? `Dokumente von "${sender}" gehören in den Ordner "${curFolder}" (nicht "${aiFolder || "unbekannt"}").`
        : `Ähnliche Dokumente (${docName || state.selectedFilename}) gehören in den Ordner "${curFolder}" (nicht "${aiFolder || "unbekannt"}").`;
    } else if (sender) {
      draft = `Dokumente von "${sender}" gehören in den Ordner "${curFolder || aiFolder || "<Zielordner>"}".`;
    } else {
      draft = `Dokumente vom Typ "${docName || "..."}" gehören in den Ordner "${curFolder || "<Zielordner>"}".`;
    }
    $("idx-ai-teach-input").value = draft;
    $("idx-ai-teach-box").hidden = false;
    $("idx-ai-teach-input").focus();
  }

  async function saveAiTeachNote(retryAfter) {
    const note = ($("idx-ai-teach-input")?.value || "").trim();
    if (!note) return;
    try {
      const resp = await shell().apiJson("/api/index/ai-notes", {
        method: "POST",
        body: JSON.stringify({ note }),
      });
      if (state.config) state.config.ai_notes = resp.ai_notes || [];
      $("idx-ai-teach-box").hidden = true;
      setFeedback($("idx-action-feedback"), "💡 KI-Hinweis gespeichert (ab sofort bei allen KI-Vorschlägen aktiv).");
      if (retryAfter) {
        await requestAiSuggestion(true);
      }
    } catch (err) {
      setFeedback($("idx-action-feedback"), `Hinweis-Fehler: ${err.message}`, true);
    }
  }

  function adoptAiSuggestion() {
    const s = state.currentAiSuggestion;
    if (!s) return;
    syncFolderDropdowns(s.target_levels || []);
    if (s.doc_date) $("idx-doc-date").value = s.doc_date;
    $("idx-doc-name").value = s.doc_name || "";
    $("idx-doc-subname").value = s.doc_sub_name || "";
    if (s.tags?.length) $("idx-tags").value = s.tags.join(", ");
    if (s.extracted_metadata && typeof s.extracted_metadata === "object") {
      populateExtractedMetadata({ ...s.extracted_metadata, parser_used: `ai:${s.model || "gemini"}` });
    }
    updateTargetPreview();
    $("idx-ai-card").hidden = true;
    setFeedback($("idx-action-feedback"), "KI-Vorschlag in die Maske übernommen.");
  }

  // ---------- Execute Move & Delete ----------

  async function executeCurrentMove(ev) {
    if (ev) ev.preventDefault();
    const levels = getSelectedLevels();
    if (!state.selectedFilename || !levels.length) {
      setFeedback($("idx-action-feedback"), "Bitte zuerst einen Zielordner auswählen.", true);
      return;
    }
    const prop = state.currentAnalysis?.proposal || {};
    const usingAi =
      state.currentAiSuggestion &&
      state.currentAiSuggestion.target_relpath === levels.join("/");
    const tags = ($("idx-tags").value || "")
      .split(",")
      .map((s) => s.trim())
      .filter(Boolean);

    const chosenFolder = levels.join("/");
    const chosenDocName = $("idx-doc-name").value.trim();
    const aiFeedback = state.currentAiSuggestion
      ? {
          model: state.currentAiSuggestion.model || null,
          suggested_target_relpath: state.currentAiSuggestion.target_relpath || "",
          suggested_doc_name: state.currentAiSuggestion.doc_name || "",
          suggested_doc_sub_name: state.currentAiSuggestion.doc_sub_name || "",
          corrected:
            (state.currentAiSuggestion.target_relpath || "") !== chosenFolder ||
            (state.currentAiSuggestion.doc_name || "") !== chosenDocName,
        }
      : null;

    const payload = {
      filename: state.selectedFilename,
      target_relpath: chosenFolder,
      doc_date: $("idx-doc-date").value || null,
      doc_name: chosenDocName,
      doc_sub_name: $("idx-doc-subname").value.trim(),
      tags,
      notes: $("idx-notes").value.trim() || null,
      backup_enabled: Boolean($("idx-opt-backup").checked),
      suggestion_source: usingAi ? "ai" : prop.source === "none" ? "manual" : prop.source || "manual",
      matched_rule_id: usingAi ? null : prop.matched_rule_id || null,
      confidence: usingAi ? state.currentAiSuggestion.confidence : prop.confidence || null,
      extracted_metadata: collectExtractedMetadata(),
      ai_feedback: aiFeedback,
    };

    try {
      $("btn-idx-execute").disabled = true;
      const resp = await shell().apiJson("/api/index/execute", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const rec = resp.record;
      const syncHint = resp.rescan_domain ? ` · ${resp.rescan_domain} neu gescannt` : "";
      shell().setStatus("ready", `Verschoben: ${rec.target_relpath}/${rec.target_filename}${syncHint}`);
      state.selectedFilename = null;
      await loadInbox(true);
      await shell().loadStatus();
    } catch (err) {
      setFeedback($("idx-action-feedback"), `Fehler: ${err.message}`, true);
      $("btn-idx-execute").disabled = false;
    }
  }

  async function deleteCurrentFile() {
    if (!state.selectedFilename) return;
    const fname = state.selectedFilename;
    try {
      await shell().apiJson("/api/index/delete", {
        method: "POST",
        body: JSON.stringify({ filename: fname }),
      });
      shell().setStatus("ready", `In Papierkorb (Scan\\deleted) verschoben: ${fname}`);
      state.selectedFilename = null;
      await loadInbox(true);
      await shell().loadStatus();
    } catch (err) {
      setFeedback($("idx-action-feedback"), `Löschen fehlgeschlagen: ${err.message}`, true);
    }
  }

  // ---------- History View (Single JSON Inspector + Undo) ----------

  async function loadHistory() {
    const q = ($("idx-history-search")?.value || "").trim();
    const status = ($("idx-history-status")?.value || "").trim();
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (status) params.set("status", status);
    const resp = await shell().apiJson(`/api/index/history?${params.toString()}`);
    state.historyItems = resp.documents || [];
    const badge = $("nav-index-history-count");
    if (badge) badge.textContent = String(resp.total ?? state.historyItems.length);
    renderHistoryList();
  }

  function renderHistoryList() {
    const wrap = $("idx-history-list");
    if (!wrap) return;
    if (!state.historyItems.length) {
      wrap.innerHTML = `<div class="empty-state">Noch keine indexierten Dokumente vorhanden.</div>`;
      return;
    }
    const esc = shell().escapeHtml;
    wrap.innerHTML = state.historyItems
      .map((doc) => {
        const active = doc.index_id === state.selectedHistoryId ? " active" : "";
        const pillCls = doc.status === "indexed" ? "pill-ok" : doc.status === "deleted" ? "pill-warn" : "pill-muted";
        return `
          <button type="button" class="idx-list-row${active}" data-hist-id="${esc(doc.index_id)}">
            <div class="idx-list-row-top">
              <span class="idx-list-name">${esc(doc.target_filename || doc.original_filename)}</span>
              <span class="pill ${pillCls}">${esc(doc.status)}</span>
            </div>
            <div class="idx-list-sub">${esc(doc.target_relpath || "(Papierkorb)")} · ${esc(doc.suggestion_source || "manual")}</div>
          </button>
        `;
      })
      .join("");
    wrap.querySelectorAll("[data-hist-id]").forEach((btn) => {
      btn.addEventListener("click", () => selectHistoryItem(btn.getAttribute("data-hist-id")));
    });
  }

  async function selectHistoryItem(indexId) {
    state.selectedHistoryId = indexId;
    renderHistoryList();
    const resp = await shell().apiJson(`/api/index/history/${encodeURIComponent(indexId)}`);
    const rec = resp.record;
    $("idx-hist-title").textContent = rec.target_filename || rec.original_filename;
    $("idx-hist-meta-path").textContent = `data/index_client/documents/${rec.meta_file || ""}`;
    $("idx-hist-empty").hidden = true;
    $("idx-hist-json").hidden = false;
    $("idx-hist-json").textContent = JSON.stringify(rec, null, 2);

    const openPdf = $("idx-hist-open-pdf");
    openPdf.href = `/api/index/history/${encodeURIComponent(indexId)}/file`;
    openPdf.hidden = !resp.file_exists;
    $("btn-idx-undo").hidden = rec.status === "undone" || !resp.file_exists;
  }

  async function undoSelectedHistory() {
    if (!state.selectedHistoryId) return;
    try {
      await shell().apiJson(`/api/index/undo/${encodeURIComponent(state.selectedHistoryId)}`, {
        method: "POST",
      });
      shell().setStatus("ready", "Rückgängig ausgeführt — Datei zurück in Scan\\ verschoben.");
      await loadHistory();
      await selectHistoryItem(state.selectedHistoryId);
      await shell().loadStatus();
    } catch (err) {
      shell().setStatus("error", `Undo fehlgeschlagen: ${err.message}`);
    }
  }

  // ---------- Rules View & Test Console ----------

  async function loadRules() {
    const resp = await shell().apiJson("/api/index/rules");
    state.rules = resp.rules || [];
    const badge = $("nav-index-rules-count");
    if (badge) badge.textContent = String(state.rules.length);
    renderRulesList();
  }

  function renderRulesList() {
    const wrap = $("idx-rules-list");
    if (!wrap) return;
    const q = ($("idx-rules-search")?.value || "").trim().toLowerCase();
    const filtered = state.rules.filter((r) => {
      if (!q) return true;
      const hay = `${r.name} ${r.target_relpath} ${(r.conditions || []).map((c) => c.pattern).join(" ")}`.toLowerCase();
      return hay.includes(q);
    });
    const esc = shell().escapeHtml;
    wrap.innerHTML = filtered
      .map((r) => {
        const active = r.id === state.selectedRuleId ? " active" : "";
        return `
          <button type="button" class="idx-list-row${active}" data-rule-id="${esc(r.id)}">
            <div class="idx-list-row-top">
              <span class="idx-list-name">${esc(r.name)}</span>
              <span class="pill ${r.enabled ? "pill-ok" : "pill-muted"}">${esc(r.origin || "rule")} · ${r.hit_count || 0}</span>
            </div>
            <div class="idx-list-sub">→ ${esc(r.target_relpath)}</div>
          </button>
        `;
      })
      .join("");
    wrap.querySelectorAll("[data-rule-id]").forEach((btn) => {
      btn.addEventListener("click", () => selectRule(btn.getAttribute("data-rule-id")));
    });
  }

  function selectRule(ruleId) {
    state.selectedRuleId = ruleId;
    renderRulesList();
    const r = state.rules.find((x) => x.id === ruleId);
    if (!r) return;
    $("idx-rule-editor-title").textContent = `Regel bearbeiten: ${r.name}`;
    $("idx-rule-id").value = r.id;
    $("idx-rule-name").value = r.name || "";
    $("idx-rule-target").value = r.target_relpath || "";
    $("idx-rule-docname").value = r.doc_name || "";
    $("idx-rule-docsubname").value = r.doc_sub_name || "";
    $("idx-rule-conditions").value = (r.conditions || []).map((c) => c.pattern).join("\n");
    $("idx-rule-excludes").value = (r.exclude_patterns || []).join("\n");
    $("idx-rule-priority").value = String(r.priority ?? 100);
    $("idx-rule-tags").value = (r.tags || []).join(", ");
    $("idx-rule-enabled").checked = Boolean(r.enabled ?? true);
    $("idx-rule-stop").checked = Boolean(r.stop_rules);
    $("btn-idx-rule-delete").hidden = false;
    setFeedback($("idx-rule-feedback"), "");
  }

  function startNewRule() {
    state.selectedRuleId = null;
    renderRulesList();
    $("idx-rule-editor-title").textContent = "Neue Regel anlegen";
    $("idx-rule-id").value = "";
    $("idx-rule-name").value = "";
    $("idx-rule-target").value = "";
    $("idx-rule-docname").value = "";
    $("idx-rule-docsubname").value = "";
    $("idx-rule-conditions").value = "";
    $("idx-rule-excludes").value = "";
    $("idx-rule-priority").value = "110";
    $("idx-rule-tags").value = "";
    $("idx-rule-enabled").checked = true;
    $("idx-rule-stop").checked = false;
    $("btn-idx-rule-delete").hidden = true;
    setFeedback($("idx-rule-feedback"), "");
  }

  async function saveRuleForm(ev) {
    ev.preventDefault();
    const rid = $("idx-rule-id").value.trim() || null;
    const conditions = $("idx-rule-conditions")
      .value.split("\n")
      .map((s) => s.trim())
      .filter(Boolean)
      .map((pattern) => ({ pattern, is_regex: true }));
    const exclude_patterns = $("idx-rule-excludes")
      .value.split("\n")
      .map((s) => s.trim())
      .filter(Boolean);
    const payload = {
      id: rid,
      name: $("idx-rule-name").value.trim(),
      origin: rid ? state.rules.find((x) => x.id === rid)?.origin || "custom" : "custom",
      enabled: $("idx-rule-enabled").checked,
      priority: Number($("idx-rule-priority").value || 100),
      stop_rules: $("idx-rule-stop").checked,
      conditions,
      exclude_patterns,
      target_relpath: $("idx-rule-target").value.trim(),
      doc_name: $("idx-rule-docname").value.trim(),
      doc_sub_name: $("idx-rule-docsubname").value.trim(),
      tags: ($("idx-rule-tags").value || "").split(",").map((s) => s.trim()).filter(Boolean),
    };
    try {
      const url = rid ? `/api/index/rules/${encodeURIComponent(rid)}` : "/api/index/rules";
      const resp = await shell().apiJson(url, {
        method: rid ? "PUT" : "POST",
        body: JSON.stringify(payload),
      });
      await loadRules();
      selectRule(resp.rule.id);
      setFeedback($("idx-rule-feedback"), "Regel gespeichert.");
    } catch (err) {
      setFeedback($("idx-rule-feedback"), err.message, true);
    }
  }

  async function deleteSelectedRule() {
    if (!state.selectedRuleId) return;
    try {
      await shell().apiJson(`/api/index/rules/${encodeURIComponent(state.selectedRuleId)}`, {
        method: "DELETE",
      });
      startNewRule();
      await loadRules();
      setFeedback($("idx-rule-feedback"), "Regel gelöscht.");
    } catch (err) {
      setFeedback($("idx-rule-feedback"), err.message, true);
    }
  }

  async function runRuleTest() {
    const text = $("idx-rule-test-text").value || "";
    const doc_date = $("idx-rule-test-date").value || null;
    const out = $("idx-rule-test-result");
    try {
      const resp = await shell().apiJson("/api/index/rules/test", {
        method: "POST",
        body: JSON.stringify({ text, doc_date }),
      });
      if (!resp.matched) {
        out.textContent = "Keine Regel getroffen.";
        return;
      }
      const esc = shell().escapeHtml;
      out.innerHTML = (resp.all_matches || [])
        .map(
          (m, idx) =>
            `<div><strong>${idx === 0 ? "★ Gewinner: " : "• "}${esc(m.rule_name)}</strong> (${m.matched_conditions} Bed., Prio ${m.priority}) → <code>${esc(m.target_relpath)}</code> · ${esc(m.doc_name)}${m.doc_sub_name ? "-" + esc(m.doc_sub_name) : ""}</div>`
        )
        .join("");
    } catch (err) {
      out.textContent = `Fehler: ${err.message}`;
    }
  }

  // ---------- Modals (Learn Rule, New Folder, Config) ----------

  function openLearnModal() {
    const data = state.currentAnalysis || {};
    const levels = getSelectedLevels();
    $("idx-learn-name").value = $("idx-doc-name").value.trim() || (data.keyword_suggestions || [])[0] || "Neue Regel";
    $("idx-learn-target").value = levels.join("/");
    $("idx-learn-docname").value = $("idx-doc-name").value.trim();
    $("idx-learn-docsubname").value = $("idx-doc-subname").value.trim();
    const kws = data.keyword_suggestions || [];
    $("idx-learn-conditions").value = kws.slice(0, 2).join("\n");
    const esc = shell().escapeHtml;
    const chips = $("idx-learn-chips");
    chips.innerHTML = kws
      .map((k) => `<button type="button" class="idx-chip-btn" data-kw="${esc(k)}">+ ${esc(k)}</button>`)
      .join("");
    chips.querySelectorAll("[data-kw]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const ta = $("idx-learn-conditions");
        const kw = btn.getAttribute("data-kw");
        const lines = ta.value.split("\n").map((s) => s.trim()).filter(Boolean);
        if (!lines.includes(kw)) {
          lines.push(kw);
          ta.value = lines.join("\n");
        }
      });
    });
    $("idx-learn-modal").hidden = false;
  }

  async function saveLearnedRule(ev) {
    ev.preventDefault();
    const conditions = $("idx-learn-conditions")
      .value.split("\n")
      .map((s) => s.trim())
      .filter(Boolean)
      .map((pattern) => ({ pattern, is_regex: false }));
    try {
      await shell().apiJson("/api/index/rules", {
        method: "POST",
        body: JSON.stringify({
          name: $("idx-learn-name").value.trim(),
          origin: "learned",
          enabled: true,
          priority: 120,
          stop_rules: false,
          conditions,
          exclude_patterns: [],
          target_relpath: $("idx-learn-target").value.trim(),
          doc_name: $("idx-learn-docname").value.trim(),
          doc_sub_name: $("idx-learn-docsubname").value.trim(),
          tags: ($("idx-tags").value || "").split(",").map((s) => s.trim()).filter(Boolean),
        }),
      });
      $("idx-learn-modal").hidden = true;
      setFeedback($("idx-action-feedback"), "★ Neue Regel gelernt und in rules.json gespeichert!");
      await shell().loadStatus();
    } catch (err) {
      setFeedback($("idx-action-feedback"), `Regel-Fehler: ${err.message}`, true);
    }
  }

  function openConfigModal() {
    const c = state.config || {};
    $("idx-cfg-scan-root").value = c.scan_root || "";
    $("idx-cfg-target-root").value = c.target_root || "";
    $("idx-cfg-backup-dir").value = c.backup_dir || "";
    $("idx-cfg-trash-dir").value = c.trash_dir || "";
    $("idx-cfg-excluded").value = (c.excluded_folders || []).join(", ");
    $("idx-cfg-ignored-dates").value = (c.ignored_dates || []).join(", ");
    $("idx-cfg-ai-model").value = c.ai_model || "gemini-helium";
    $("idx-cfg-ai-keystore").value = c.ai_keystore_name || "home-office-gemini";
    $("idx-cfg-ai-notes").value = (c.ai_notes || []).join("\n");
    $("idx-cfg-ai-system").value = c.ai_system_instruction || state.configDefaults.ai_system_instruction || "";
    $("idx-cfg-ai-prompt").value = c.ai_prompt_template || state.configDefaults.ai_prompt_template || "";
    $("idx-cfg-backup-enabled").checked = Boolean(c.backup_enabled ?? true);
    $("idx-cfg-auto-ocr").checked = Boolean(c.auto_ocr_enabled ?? true);
    $("idx-cfg-auto-rescan").checked = Boolean(c.auto_rescan_domains ?? true);
    $("idx-config-modal").hidden = false;
  }

  async function saveConfigModal(ev) {
    ev.preventDefault();
    try {
      await shell().apiJson("/api/index/config", {
        method: "PUT",
        body: JSON.stringify({
          scan_root: $("idx-cfg-scan-root").value.trim(),
          target_root: $("idx-cfg-target-root").value.trim(),
          backup_dir: $("idx-cfg-backup-dir").value.trim(),
          trash_dir: $("idx-cfg-trash-dir").value.trim(),
          excluded_folders: $("idx-cfg-excluded").value.split(",").map((s) => s.trim()).filter(Boolean),
          ignored_dates: $("idx-cfg-ignored-dates").value.split(",").map((s) => s.trim()).filter(Boolean),
          ai_model: $("idx-cfg-ai-model").value.trim() || "gemini-helium",
          ai_keystore_name: $("idx-cfg-ai-keystore").value.trim() || "home-office-gemini",
          ai_notes: $("idx-cfg-ai-notes").value.split("\n").map((s) => s.trim()).filter(Boolean),
          ai_system_instruction: $("idx-cfg-ai-system").value.trim(),
          ai_prompt_template: $("idx-cfg-ai-prompt").value.trim(),
          backup_enabled: $("idx-cfg-backup-enabled").checked,
          auto_ocr_enabled: $("idx-cfg-auto-ocr").checked,
          auto_rescan_domains: $("idx-cfg-auto-rescan").checked,
        }),
      });
      $("idx-config-modal").hidden = true;
      await loadInbox(true);
      await shell().loadStatus();
    } catch (err) {
      shell().setStatus("error", `Konfiguration fehlgeschlagen: ${err.message}`);
    }
  }

  async function createSubfolderSubmit(ev) {
    ev.preventDefault();
    const rel = $("idx-folder-relpath").value.trim();
    if (!rel) return;
    try {
      const resp = await shell().apiJson("/api/index/folders", {
        method: "POST",
        body: JSON.stringify({ relpath: rel }),
      });
      $("idx-folder-modal").hidden = true;
      await loadConfigAndFolders();
      syncFolderDropdowns(resp.levels || []);
      setFeedback($("idx-action-feedback"), `Ordner bereit: ${resp.relpath}`);
    } catch (err) {
      shell().setStatus("error", `Ordner-Fehler: ${err.message}`);
    }
  }

  // ---------- Event Wiring ----------

  function initEvents() {
    $("btn-idx-reload")?.addEventListener("click", () => loadInbox(true));
    $("idx-inbox-search")?.addEventListener("input", renderInboxList);
    $("btn-idx-reanalyze")?.addEventListener("click", () => selectInboxFile(state.selectedFilename));
    $("btn-idx-ai-suggest")?.addEventListener("click", () => requestAiSuggestion(false));
    $("btn-idx-ai-adopt")?.addEventListener("click", adoptAiSuggestion);
    $("btn-idx-ai-teach")?.addEventListener("click", openAiTeachBox);
    $("btn-idx-ai-refresh")?.addEventListener("click", () => requestAiSuggestion(true));
    $("btn-idx-ai-teach-save-retry")?.addEventListener("click", () => saveAiTeachNote(true));
    $("btn-idx-ai-teach-save")?.addEventListener("click", () => saveAiTeachNote(false));
    $("btn-idx-ai-teach-cancel")?.addEventListener("click", () => { $("idx-ai-teach-box").hidden = true; });
    $("btn-idx-ai-close")?.addEventListener("click", () => { $("idx-ai-card").hidden = true; });
    $("idx-index-form")?.addEventListener("submit", executeCurrentMove);
    $("btn-idx-delete")?.addEventListener("click", deleteCurrentFile);
    $("btn-idx-learn")?.addEventListener("click", openLearnModal);
    $("btn-idx-add-item")?.addEventListener("click", () => {
      state.currentLineItems.push({ description: "", quantity: 1, unit_price: null, total: null });
      renderLineItems();
    });

    ["idx-lvl-1", "idx-lvl-2", "idx-lvl-3", "idx-lvl-4"].forEach((id, idx) => {
      $(id)?.addEventListener("change", () => {
        const cur = getSelectedLevels().slice(0, idx + 1);
        syncFolderDropdowns(cur);
      });
    });
    ["idx-doc-date", "idx-doc-name", "idx-doc-subname"].forEach((id) => {
      $(id)?.addEventListener("input", updateTargetPreview);
    });

    // Quick path autocomplete
    const qInput = $("idx-folder-quick");
    const qBox = $("idx-folder-quick-results");
    qInput?.addEventListener("input", () => {
      const q = qInput.value.trim().toLowerCase();
      if (!q) { qBox.hidden = true; return; }
      const tokens = q.split(/\s+/);
      const hits = state.folderPaths.filter((p) => tokens.every((t) => p.toLowerCase().includes(t))).slice(0, 12);
      const esc = shell().escapeHtml;
      qBox.innerHTML = hits.length
        ? hits.map((p) => `<button type="button" class="idx-quick-pick" data-qpath="${esc(p)}">${esc(p.replace(/\//g, " / "))}</button>`).join("")
        : `<div class="idx-quick-pick">Kein Ordner gefunden</div>`;
      qBox.querySelectorAll("[data-qpath]").forEach((btn) => {
        btn.addEventListener("click", () => {
          syncFolderDropdowns(btn.getAttribute("data-qpath").split("/"));
          qInput.value = "";
          qBox.hidden = true;
        });
      });
      qBox.hidden = false;
    });
    document.addEventListener("click", (ev) => {
      if (qBox && !qBox.hidden && ev.target !== qInput && !qBox.contains(ev.target)) {
        qBox.hidden = true;
      }
    });

    document.querySelectorAll(".idx-prev-tab").forEach((btn) => {
      btn.addEventListener("click", () => setPreviewTab(btn.getAttribute("data-idx-tab")));
    });

    // History
    $("btn-idx-history-reload")?.addEventListener("click", loadHistory);
    $("idx-history-search")?.addEventListener("input", loadHistory);
    $("idx-history-status")?.addEventListener("change", loadHistory);
    $("btn-idx-undo")?.addEventListener("click", undoSelectedHistory);

    // Rules
    $("idx-rules-search")?.addEventListener("input", renderRulesList);
    $("btn-idx-rule-new")?.addEventListener("click", startNewRule);
    $("idx-rule-form")?.addEventListener("submit", saveRuleForm);
    $("btn-idx-rule-delete")?.addEventListener("click", deleteSelectedRule);
    $("btn-idx-rule-test")?.addEventListener("click", runRuleTest);

    // Modals
    $("idx-learn-form")?.addEventListener("submit", saveLearnedRule);
    $("btn-idx-learn-close")?.addEventListener("click", () => { $("idx-learn-modal").hidden = true; });
    $("btn-idx-learn-cancel")?.addEventListener("click", () => { $("idx-learn-modal").hidden = true; });

    $("btn-idx-new-folder")?.addEventListener("click", () => {
      const prefix = getSelectedLevels().join("/");
      $("idx-folder-relpath").value = prefix ? `${prefix}/` : "";
      $("idx-folder-modal").hidden = false;
    });
    $("idx-folder-form")?.addEventListener("submit", createSubfolderSubmit);
    $("btn-idx-folder-close")?.addEventListener("click", () => { $("idx-folder-modal").hidden = true; });
    $("btn-idx-folder-cancel")?.addEventListener("click", () => { $("idx-folder-modal").hidden = true; });

    $("btn-idx-config")?.addEventListener("click", openConfigModal);
    $("btn-idx-rules-config")?.addEventListener("click", openConfigModal);
    $("idx-config-form")?.addEventListener("submit", saveConfigModal);
    $("btn-idx-cfg-close")?.addEventListener("click", () => { $("idx-config-modal").hidden = true; });
    $("btn-idx-cfg-cancel")?.addEventListener("click", () => { $("idx-config-modal").hidden = true; });
    $("btn-idx-cfg-reset-prompt")?.addEventListener("click", () => {
      $("idx-cfg-ai-system").value = state.configDefaults.ai_system_instruction || "";
      $("idx-cfg-ai-prompt").value = state.configDefaults.ai_prompt_template || "";
    });

    // Keyboard shortcuts inside Inbox view (Ctrl+Enter = Execute, Alt+Down/Up = Next/Prev)
    document.addEventListener("keydown", (ev) => {
      if ($("details-view-index-inbox")?.hidden) return;
      if (ev.ctrlKey && ev.key === "Enter" && !$("btn-idx-execute").disabled) {
        ev.preventDefault();
        executeCurrentMove();
      } else if (ev.altKey && (ev.key === "ArrowDown" || ev.key === "ArrowUp")) {
        const idx = state.inboxFiles.findIndex((f) => f.filename === state.selectedFilename);
        if (idx < 0) return;
        const nextIdx = ev.key === "ArrowDown" ? Math.min(state.inboxFiles.length - 1, idx + 1) : Math.max(0, idx - 1);
        if (nextIdx !== idx) {
          ev.preventDefault();
          selectInboxFile(state.inboxFiles[nextIdx].filename);
        }
      }
    });
  }

  window.HomeOfficeIndexClient = {
    onActivateInbox: () => loadInbox(true),
    onActivateHistory: () => loadHistory(),
    onActivateRules: async () => {
      await loadConfigAndFolders();
      await loadRules();
    },
    refresh: async (view) => {
      if (view === "index-inbox") await loadInbox(true);
      else if (view === "index-history") await loadHistory();
      else if (view === "index-rules") await loadRules();
    },
  };

  initEvents();
})();

/* Home-Office Aerzte – Auswertung Labor (Werteliste + Pivot-Matrix X=Datum, Y=Laborwert) */

(() => {
  "use strict";

  const state = {
    data: null, // raw response from /api/aerzte/lab-matrix
    selectedParams: null, // null = all active; Set<string> = explicit selection
    collapsedListCats: new Set(),
    collapsedMatrixCats: new Set(),
    newestFirst: true,
    activeCellKey: null,
    filterTimer: null,
    loadedOnce: false,
  };

  const els = {
    workspace: document.getElementById("workspace"),
    navBadge: document.getElementById("nav-aerzte-labor-count"),
    subtitle: document.getElementById("lab-view-subtitle"),
    matrixSubtitle: document.getElementById("lab-matrix-subtitle"),
    btnReload: document.getElementById("btn-lab-reload"),
    btnToggleFilters: document.getElementById("btn-lab-toggle-filters"),
    btnSortOrder: document.getElementById("btn-lab-sort-order"),
    btnExportCsv: document.getElementById("btn-lab-export-csv"),

    filterQuery: document.getElementById("lab-filter-query"),
    filterCategory: document.getElementById("lab-filter-category"),
    filterFlag: document.getElementById("lab-filter-flag"),
    filterDateFrom: document.getElementById("lab-filter-date-from"),
    filterDateTo: document.getElementById("lab-filter-date-to"),
    optSynonyms: document.getElementById("lab-opt-synonyms"),
    optMulti: document.getElementById("lab-opt-multi"),
    btnFilterReset: document.getElementById("btn-lab-filter-reset"),

    selectionInfo: document.getElementById("lab-param-selection-info"),
    btnSelectAll: document.getElementById("btn-lab-select-all"),
    btnSelectAbnormal: document.getElementById("btn-lab-select-abnormal"),
    btnSelectNone: document.getElementById("btn-lab-select-none"),
    paramList: document.getElementById("lab-param-list"),

    sumParams: document.getElementById("lab-sum-params"),
    sumDates: document.getElementById("lab-sum-dates"),
    sumAbnormal: document.getElementById("lab-sum-abnormal"),

    matrixWrap: document.getElementById("lab-matrix-wrap"),
    cellDetail: document.getElementById("lab-cell-detail"),
  };

  function shell() {
    return window.HomeOfficeShell;
  }

  function escapeHtml(val) {
    return shell().escapeHtml(val);
  }

  function formatDate(iso) {
    return shell().formatDate(iso);
  }

  function flagSymbol(flag) {
    const f = String(flag || "").toLowerCase();
    if (f === "high") return " ↑";
    if (f === "low") return " ↓";
    if (f === "abnormal") return " !";
    return "";
  }

  function flagLabel(flag) {
    const f = String(flag || "").toLowerCase();
    if (f === "high") return "Erhöht (↑)";
    if (f === "low") return "Erniedrigt (↓)";
    if (f === "abnormal") return "Auffällig (!)";
    if (f === "normal") return "Normal";
    return "Ohne Bewertung";
  }

  function flagClass(flag) {
    const f = String(flag || "").toLowerCase();
    if (f === "high") return "flag-high";
    if (f === "low") return "flag-low";
    if (f === "abnormal") return "flag-abnormal";
    return "";
  }

  async function fetchMatrix() {
    const params = new URLSearchParams();
    params.set("group_synonyms", els.optSynonyms && els.optSynonyms.checked ? "true" : "false");
    if (els.filterDateFrom && els.filterDateFrom.value) {
      params.set("date_from", els.filterDateFrom.value);
    }
    if (els.filterDateTo && els.filterDateTo.value) {
      params.set("date_to", els.filterDateTo.value);
    }

    shell().setStatus("working", "Lade Laborwerte …");
    try {
      const data = await shell().apiJson(`/api/aerzte/lab-matrix?${params.toString()}`);
      state.data = data;
      state.loadedOnce = true;

      if (els.navBadge) {
        els.navBadge.textContent = String(data.summary?.all_unique_parameters ?? data.rows?.length ?? 0);
      }

      // Prune explicit selection if parameter names changed (e.g. synonyms toggled)
      if (state.selectedParams !== null) {
        const validSet = new Set((data.rows || []).map((r) => r.parameter));
        const pruned = new Set([...state.selectedParams].filter((p) => validSet.has(p)));
        state.selectedParams = pruned.size > 0 ? pruned : null;
      }

      populateCategoryFilter(data.categories || []);
      renderAll();
      shell().setStatus(
        "ready",
        `Auswertung Labor geladen: ${data.summary?.all_unique_parameters ?? 0} Werte aus ${data.summary?.unique_documents ?? 0} Dokumenten`
      );
    } catch (err) {
      shell().setStatus("error", `Laborwerte konnten nicht geladen werden: ${err.message}`);
      if (els.matrixWrap) {
        els.matrixWrap.innerHTML = `<div class="empty-state">Fehler beim Laden: ${escapeHtml(err.message)}</div>`;
      }
    }
  }

  function populateCategoryFilter(categories) {
    if (!els.filterCategory) return;
    const prev = els.filterCategory.value;
    els.filterCategory.innerHTML =
      `<option value="">Alle Kategorien (${categories.length})</option>` +
      categories.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
    if (categories.includes(prev)) {
      els.filterCategory.value = prev;
    }
  }

  function getFilteredCatalogRows() {
    const rows = state.data?.rows || [];
    const q = (els.filterQuery?.value || "").trim().toLowerCase();
    const cat = (els.filterCategory?.value || "").trim().toLowerCase();
    const flag = (els.filterFlag?.value || "").trim().toLowerCase();
    const multiOnly = Boolean(els.optMulti?.checked);

    return rows.filter((row) => {
      if (cat && String(row.category || "").toLowerCase() !== cat) return false;
      if (multiOnly && (row.count || 0) < 2) return false;
      if (q) {
        const hay = [row.parameter, row.category, row.unit, ...(row.raw_parameters || [])].join(" ").toLowerCase();
        if (!hay.includes(q)) return false;
      }
      if (flag) {
        const vals = Object.values(row.cells || {});
        if (flag === "abnormal") {
          if (!vals.some((c) => ["high", "low", "abnormal"].includes(String(c.flag || "").toLowerCase()))) {
            return false;
          }
        } else {
          if (!vals.some((c) => String(c.flag || "").toLowerCase() === flag)) {
            return false;
          }
        }
      }
      return true;
    });
  }

  function getMatrixRowsAndColumns(catalogRows) {
    const activeRows =
      state.selectedParams === null
        ? catalogRows
        : catalogRows.filter((r) => state.selectedParams.has(r.parameter));

    const activeDateSet = new Set();
    activeRows.forEach((r) => {
      Object.keys(r.cells || {}).forEach((d) => activeDateSet.add(d));
    });

    let cols = (state.data?.columns || []).filter((c) => activeDateSet.has(c.date));
    if (state.newestFirst) {
      cols = [...cols].reverse();
    }
    return { activeRows, cols };
  }

  function groupRowsByCategory(rows) {
    const groups = [];
    let current = null;
    for (const row of rows) {
      const cat = row.category || "Sonstige";
      if (!current || current.cat !== cat) {
        current = { cat, rows: [] };
        groups.push(current);
      }
      current.rows.push(row);
    }
    return groups;
  }

  function renderParamList(catalogRows) {
    if (!els.paramList) return;
    const prevScrollTop = els.paramList.scrollTop;

    if (!catalogRows.length) {
      els.paramList.innerHTML = `<div class="empty-state">Keine Laborwerte für diesen Filter gefunden.</div>`;
      if (els.selectionInfo) els.selectionInfo.textContent = "0 Werte";
      return;
    }

    const activeCount =
      state.selectedParams === null
        ? catalogRows.length
        : catalogRows.filter((r) => state.selectedParams.has(r.parameter)).length;

    if (els.selectionInfo) {
      els.selectionInfo.textContent =
        state.selectedParams === null
          ? `Alle ${catalogRows.length} Werte aktiv`
          : `${activeCount} von ${catalogRows.length} ausgewählt`;
    }

    const groups = groupRowsByCategory(catalogRows);
    const html = [];

    for (const { cat, rows } of groups) {
      const isCollapsed = state.collapsedListCats.has(cat);
      const selectedInCat =
        state.selectedParams === null
          ? rows.length
          : rows.filter((r) => state.selectedParams.has(r.parameter)).length;
      const allInCat = selectedInCat === rows.length;
      const someInCat = selectedInCat > 0 && !allInCat;
      const toggleStateCls = allInCat ? " is-all" : someInCat ? " is-partial" : " is-none";
      const toggleIcon = allInCat ? "✓" : someInCat ? "◐" : "○";
      const toggleTitle = allInCat
        ? `Alle ${rows.length} Werte in „${cat}“ abwählen`
        : `Alle ${rows.length} Werte in „${cat}“ auswählen`;

      html.push(`
        <div class="lab-param-cat-header${isCollapsed ? " is-collapsed" : ""}" data-cat="${escapeHtml(cat)}" role="button" tabindex="0" aria-expanded="${isCollapsed ? "false" : "true"}" title="${isCollapsed ? "Bereich aufklappen" : "Bereich einklappen"}">
          <span class="lab-cat-header-left">
            <span class="lab-cat-chevron" aria-hidden="true">${isCollapsed ? "▸" : "▾"}</span>
            <span class="lab-cat-label">${escapeHtml(cat)}</span>
          </span>
          <button type="button" class="lab-cat-toggle-btn${toggleStateCls}" data-cat="${escapeHtml(cat)}" title="${escapeHtml(toggleTitle)}" aria-pressed="${allInCat ? "true" : "false"}">${toggleIcon} ${selectedInCat}/${rows.length}</button>
        </div>
      `);

      if (isCollapsed) continue;

      for (const row of rows) {
        const checked = state.selectedParams === null || state.selectedParams.has(row.parameter);
        const rawHint =
          row.raw_parameters && row.raw_parameters.length > 1
            ? ` · ${row.raw_parameters.length} Schreibweisen`
            : "";
        const unitRef = [row.unit, row.reference_range ? `Ref: ${row.reference_range}` : ""].filter(Boolean).join(" · ");
        html.push(`
          <label class="lab-param-item${checked ? " is-selected" : ""}" data-param="${escapeHtml(row.parameter)}">
            <input type="checkbox" class="lab-param-cb" data-param="${escapeHtml(row.parameter)}" ${checked ? "checked" : ""} />
            <div class="lab-param-main">
              <div class="lab-param-name" title="${escapeHtml(row.parameter)}">${escapeHtml(row.parameter)}</div>
              <div class="lab-param-meta">${escapeHtml(unitRef || cat)}${escapeHtml(rawHint)}</div>
            </div>
            <div class="lab-param-badges">
              ${row.abnormal_count > 0 ? `<span class="lab-badge-abn" title="${row.abnormal_count} auffällige Messwerte">↑↓ ${row.abnormal_count}</span>` : ""}
              <span class="nav-badge" title="${row.count} Messdaten">${row.count}</span>
            </div>
          </label>
        `);
      }
    }
    els.paramList.innerHTML = html.join("");
    els.paramList.scrollTop = prevScrollTop;

    const rowsByCat = new Map(groups.map((g) => [g.cat, g.rows]));

    els.paramList.querySelectorAll(".lab-param-cat-header[data-cat]").forEach((hdr) => {
      const toggleExpand = () => {
        const cat = hdr.getAttribute("data-cat");
        if (!cat) return;
        if (state.collapsedListCats.has(cat)) {
          state.collapsedListCats.delete(cat);
        } else {
          state.collapsedListCats.add(cat);
        }
        renderParamList(catalogRows);
      };
      hdr.addEventListener("click", (e) => {
        if (e.target.closest(".lab-cat-toggle-btn")) return;
        toggleExpand();
      });
      hdr.addEventListener("keydown", (e) => {
        if (e.target.closest(".lab-cat-toggle-btn")) return;
        if (e.key === "Enter" || e.key === " ") {
          e.preventDefault();
          toggleExpand();
        }
      });
    });

    els.paramList.querySelectorAll(".lab-cat-toggle-btn[data-cat]").forEach((btn) => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        const cat = btn.getAttribute("data-cat");
        const catRows = rowsByCat.get(cat) || [];
        if (!catRows.length) return;

        if (state.selectedParams === null) {
          state.selectedParams = new Set(catalogRows.map((r) => r.parameter));
          catRows.forEach((r) => state.selectedParams.delete(r.parameter));
        } else {
          const allSelected = catRows.every((r) => state.selectedParams.has(r.parameter));
          if (allSelected) {
            catRows.forEach((r) => state.selectedParams.delete(r.parameter));
          } else {
            catRows.forEach((r) => state.selectedParams.add(r.parameter));
          }
        }
        renderAll();
      });
    });

    els.paramList.querySelectorAll(".lab-param-cb").forEach((cb) => {
      cb.addEventListener("change", () => {
        const paramName = cb.getAttribute("data-param");
        if (!paramName) return;
        if (state.selectedParams === null) {
          state.selectedParams = new Set(catalogRows.map((r) => r.parameter));
        }
        if (cb.checked) {
          state.selectedParams.add(paramName);
        } else {
          state.selectedParams.delete(paramName);
        }
        renderAll();
      });
    });
  }

  function renderMatrix(activeRows, cols) {
    if (!els.matrixWrap) return;
    const prevScrollTop = els.matrixWrap.scrollTop;
    const prevScrollLeft = els.matrixWrap.scrollLeft;

    if (!activeRows.length || !cols.length) {
      els.matrixWrap.innerHTML = `<div class="empty-state">Keine Werte ausgewählt oder keine Messungen im gewählten Zeitraum.</div>`;
      return;
    }

    const colHeads = cols
      .map((col) => {
        const docs = col.docs || [];
        const docLinks = docs
          .map((d, idx) => {
            const url = `/api/aerzte/documents/${encodeURIComponent(d.doc_id)}/file`;
            const label = docs.length > 1 ? `PDF ${idx + 1}` : "PDF";
            const tip = `${d.doc_title || d.doc_filename} (${d.doc_filename})`;
            return `<a class="lab-doc-link" href="${url}" target="_blank" rel="noopener" title="${escapeHtml(tip)}">📄 ${label}</a>`;
          })
          .join("");
        return `
          <th>
            <div class="lab-date-head">
              <span class="lab-date-str">${escapeHtml(formatDate(col.date))}</span>
              <div class="lab-date-docs">${docLinks}</div>
            </div>
          </th>
        `;
      })
      .join("");

    const groups = groupRowsByCategory(activeRows);
    const bodyRows = [];
    const totalColSpan = cols.length + 2;

    for (const { cat, rows } of groups) {
      const isCollapsed = state.collapsedMatrixCats.has(cat);
      bodyRows.push(`
        <tr class="lab-cat-row${isCollapsed ? " is-collapsed" : ""}" data-cat="${escapeHtml(cat)}" aria-expanded="${isCollapsed ? "false" : "true"}" title="${isCollapsed ? "Bereich aufklappen" : "Bereich einklappen"}">
          <td class="lab-sticky-col">
            <div class="lab-cat-row-inner">
              <span class="lab-cat-chevron" aria-hidden="true">${isCollapsed ? "▸" : "▾"}</span>
              <span class="lab-cat-label">${escapeHtml(cat)}</span>
              <span class="lab-cat-count">${rows.length}</span>
            </div>
          </td>
          <td colspan="${totalColSpan - 1}"></td>
        </tr>
      `);

      if (isCollapsed) continue;

      for (const row of rows) {
        const rawTitle =
          row.raw_parameters && row.raw_parameters.length > 1
            ? `Zusammengefasste Namen: ${row.raw_parameters.join(", ")}`
            : row.parameter;

        const tds = cols
          .map((col) => {
            const cell = row.cells?.[col.date];
            if (!cell) {
              return `<td class="lab-val-cell is-empty">–</td>`;
            }
            const cellKey = `${row.parameter}||${col.date}`;
            const fCls = flagClass(cell.flag);
            const activeCls = state.activeCellKey === cellKey ? " is-active-cell" : "";
            const tipLines = [
              `${row.parameter}: ${cell.value}${cell.unit ? " " + cell.unit : ""}`,
              cell.reference_range ? `Referenz: ${cell.reference_range}` : "",
              `Bewertung: ${flagLabel(cell.flag)}`,
              `Datum: ${formatDate(col.date)}`,
              cell.raw_parameter && cell.raw_parameter !== row.parameter ? `Originalname: ${cell.raw_parameter}` : "",
              cell.doc_filename ? `Dokument: ${cell.doc_filename}` : "",
            ].filter(Boolean);
            return `<td class="lab-val-cell ${fCls}${activeCls}" data-param="${escapeHtml(row.parameter)}" data-date="${escapeHtml(col.date)}" title="${escapeHtml(tipLines.join("\n"))}">${escapeHtml(cell.value)}${flagSymbol(cell.flag)}</td>`;
          })
          .join("");

        bodyRows.push(`
          <tr>
            <td class="lab-sticky-col" title="${escapeHtml(rawTitle)}">
              <div class="lab-param-cell-title">${escapeHtml(row.parameter)}</div>
              ${row.reference_range ? `<div class="lab-param-cell-ref">Ref: ${escapeHtml(row.reference_range)}</div>` : ""}
            </td>
            <td class="lab-sticky-unit">${escapeHtml(row.unit || "–")}</td>
            ${tds}
          </tr>
        `);
      }
    }

    els.matrixWrap.innerHTML = `
      <table class="lab-matrix-table">
        <thead>
          <tr>
            <th class="lab-sticky-col">Laborwert</th>
            <th class="lab-sticky-unit">Einheit</th>
            ${colHeads}
          </tr>
        </thead>
        <tbody>
          ${bodyRows.join("")}
        </tbody>
      </table>
    `;
    els.matrixWrap.scrollTop = prevScrollTop;
    els.matrixWrap.scrollLeft = prevScrollLeft;

    // Bind category row expand/collapse
    els.matrixWrap.querySelectorAll("tr.lab-cat-row[data-cat]").forEach((tr) => {
      tr.addEventListener("click", () => {
        const cat = tr.getAttribute("data-cat");
        if (!cat) return;
        if (state.collapsedMatrixCats.has(cat)) {
          state.collapsedMatrixCats.delete(cat);
        } else {
          state.collapsedMatrixCats.add(cat);
        }
        renderMatrix(activeRows, cols);
      });
    });

    // Bind cell click for detail bar
    const rowByName = new Map(activeRows.map((r) => [r.parameter, r]));
    els.matrixWrap.querySelectorAll(".lab-val-cell[data-param]").forEach((td) => {
      td.addEventListener("click", () => {
        const p = td.getAttribute("data-param");
        const d = td.getAttribute("data-date");
        const row = rowByName.get(p);
        const cell = row?.cells?.[d];
        if (!row || !cell) return;
        state.activeCellKey = `${p}||${d}`;
        els.matrixWrap.querySelectorAll(".lab-val-cell.is-active-cell").forEach((el) => el.classList.remove("is-active-cell"));
        td.classList.add("is-active-cell");
        renderCellDetail(row, d, cell);
      });
    });
  }

  function renderCellDetail(row, dateIso, cell) {
    if (!els.cellDetail) return;
    const pdfUrl = cell.doc_id ? `/api/aerzte/documents/${encodeURIComponent(cell.doc_id)}/file` : "";
    const fCls = flagClass(cell.flag);
    const pillCls = fCls === "flag-high" ? "pill-err" : fCls === "flag-low" || fCls === "flag-abnormal" ? "pill-warn" : "pill-ok";
    const origHint =
      cell.raw_parameter && cell.raw_parameter !== row.parameter
        ? ` <span class="subtitle" style="display:inline">(im Befund: ${escapeHtml(cell.raw_parameter)})</span>`
        : "";
    els.cellDetail.innerHTML = `
      <div class="lab-cell-detail-main">
        <strong>${escapeHtml(row.parameter)}</strong>${origHint}
        <span>·</span>
        <span><strong>${escapeHtml(cell.value)}</strong> ${escapeHtml(cell.unit || "")}</span>
        ${cell.reference_range ? `<span>· Ref: ${escapeHtml(cell.reference_range)}</span>` : ""}
        <span class="pill ${pillCls}">${escapeHtml(flagLabel(cell.flag))}</span>
        <span>· ${escapeHtml(formatDate(dateIso))}</span>
        ${cell.doc_filename ? `<span class="subtitle" style="display:inline">(${escapeHtml(cell.doc_filename)})</span>` : ""}
      </div>
      ${pdfUrl ? `<a class="btn btn-secondary btn-xs" href="${pdfUrl}" target="_blank" rel="noopener">📄 Original-PDF öffnen ↗</a>` : ""}
    `;
  }

  function renderAll() {
    if (!state.data) return;
    const catalogRows = getFilteredCatalogRows();
    const { activeRows, cols } = getMatrixRowsAndColumns(catalogRows);

    renderParamList(catalogRows);
    renderMatrix(activeRows, cols);

    const totalMeasurements = activeRows.reduce((acc, r) => acc + Object.keys(r.cells || {}).length, 0);
    const totalAbnormal = activeRows.reduce((acc, r) => acc + (r.abnormal_count || 0), 0);

    if (els.sumParams) els.sumParams.textContent = String(activeRows.length);
    if (els.sumDates) els.sumDates.textContent = String(cols.length);
    if (els.sumAbnormal) els.sumAbnormal.textContent = String(totalAbnormal);

    if (els.subtitle) {
      const s = state.data.summary || {};
      els.subtitle.textContent = `${s.all_unique_parameters ?? 0} Werte · ${s.unique_dates ?? 0} Daten · ${s.unique_documents ?? 0} Dokumente`;
    }
    if (els.matrixSubtitle) {
      els.matrixSubtitle.textContent = `${activeRows.length} Laborwerte × ${cols.length} Befunddaten (${totalMeasurements} Messwerte)`;
    }
  }

  function exportCsv() {
    if (!state.data) return;
    const catalogRows = getFilteredCatalogRows();
    const { activeRows, cols } = getMatrixRowsAndColumns(catalogRows);
    if (!activeRows.length || !cols.length) return;

    const csvEscape = (v) => {
      const s = String(v ?? "");
      return /[;"\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };

    const header = ["Kategorie", "Laborwert", "Einheit", "Referenzbereich", ...cols.map((c) => formatDate(c.date))];
    const lines = [header.map(csvEscape).join(";")];
    for (const row of activeRows) {
      const vals = cols.map((c) => {
        const cell = row.cells?.[c.date];
        return cell ? `${cell.value}${flagSymbol(cell.flag)}` : "";
      });
      lines.push([row.category || "", row.parameter, row.unit || "", row.reference_range || "", ...vals].map(csvEscape).join(";"));
    }

    const blob = new Blob(["\uFEFF" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "auswertung-labor.csv";
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  async function loadBadgeCount() {
    try {
      const data = await shell().apiJson("/api/aerzte/lab-matrix?group_synonyms=true");
      if (els.navBadge) {
        els.navBadge.textContent = String(data.summary?.all_unique_parameters ?? 0);
      }
    } catch {
      // ignore on startup
    }
  }

  function init() {
    const scheduleRender = () => {
      clearTimeout(state.filterTimer);
      state.filterTimer = setTimeout(renderAll, 120);
    };

    if (els.filterQuery) els.filterQuery.addEventListener("input", scheduleRender);
    if (els.filterCategory) els.filterCategory.addEventListener("change", renderAll);
    if (els.filterFlag) els.filterFlag.addEventListener("change", renderAll);
    if (els.optMulti) els.optMulti.addEventListener("change", renderAll);

    if (els.optSynonyms) els.optSynonyms.addEventListener("change", fetchMatrix);
    if (els.filterDateFrom) els.filterDateFrom.addEventListener("change", fetchMatrix);
    if (els.filterDateTo) els.filterDateTo.addEventListener("change", fetchMatrix);

    if (els.btnReload) els.btnReload.addEventListener("click", fetchMatrix);
    if (els.btnExportCsv) els.btnExportCsv.addEventListener("click", exportCsv);

    if (els.btnSortOrder) {
      els.btnSortOrder.addEventListener("click", () => {
        state.newestFirst = !state.newestFirst;
        els.btnSortOrder.textContent = state.newestFirst ? "Neueste zuerst" : "Älteste zuerst";
        renderAll();
      });
    }

    if (els.btnToggleFilters && els.workspace) {
      els.btnToggleFilters.addEventListener("click", () => {
        const wide = els.workspace.classList.toggle("workspace-lab-wide");
        els.btnToggleFilters.textContent = wide ? "▶ Filter einblenden" : "◀ Filter";
      });
    }

    if (els.btnFilterReset) {
      els.btnFilterReset.addEventListener("click", () => {
        const needRefetch = Boolean(
          (els.filterDateFrom && els.filterDateFrom.value) ||
            (els.filterDateTo && els.filterDateTo.value) ||
            (els.optSynonyms && !els.optSynonyms.checked)
        );
        if (els.filterQuery) els.filterQuery.value = "";
        if (els.filterCategory) els.filterCategory.value = "";
        if (els.filterFlag) els.filterFlag.value = "";
        if (els.filterDateFrom) els.filterDateFrom.value = "";
        if (els.filterDateTo) els.filterDateTo.value = "";
        if (els.optSynonyms) els.optSynonyms.checked = true;
        if (els.optMulti) els.optMulti.checked = false;
        state.selectedParams = null;
        state.collapsedListCats.clear();
        state.collapsedMatrixCats.clear();
        if (needRefetch) {
          fetchMatrix();
        } else {
          renderAll();
        }
      });
    }

    if (els.btnSelectAll) {
      els.btnSelectAll.addEventListener("click", () => {
        state.selectedParams = null;
        renderAll();
      });
    }

    if (els.btnSelectNone) {
      els.btnSelectNone.addEventListener("click", () => {
        state.selectedParams = new Set();
        renderAll();
      });
    }

    if (els.btnSelectAbnormal) {
      els.btnSelectAbnormal.addEventListener("click", () => {
        const catalogRows = getFilteredCatalogRows();
        state.selectedParams = new Set(catalogRows.filter((r) => (r.abnormal_count || 0) > 0).map((r) => r.parameter));
        renderAll();
      });
    }

    loadBadgeCount();
  }

  window.HomeOfficeLabAnalytics = {
    onActivate: async () => {
      if (els.btnToggleFilters && els.workspace) {
        const wide = els.workspace.classList.contains("workspace-lab-wide");
        els.btnToggleFilters.textContent = wide ? "▶ Filter einblenden" : "◀ Filter";
      }
      if (!state.loadedOnce) {
        await fetchMatrix();
      } else {
        renderAll();
      }
    },
    refresh: fetchMatrix,
  };

  init();
})();

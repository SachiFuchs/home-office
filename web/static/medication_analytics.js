/* Home-Office Aerzte – Medikamente (Pivot-Matrix: Y=Medikament, X=Zeit/Rezepte, Zelle=Menge & Preis) */

(() => {
  "use strict";

  const state = {
    data: null, // raw response from /api/aerzte/medication-matrix
    selectedMeds: null, // null = all active; Set<string> = explicit selection
    collapsedListCats: new Set(),
    collapsedMatrixCats: new Set(),
    newestFirst: true,
    activeCellKey: null,
    filterTimer: null,
    loadedOnce: false,
  };

  const els = {
    workspace: document.getElementById("workspace"),
    navBadge: document.getElementById("nav-aerzte-medikamente-count"),
    subtitle: document.getElementById("med-view-subtitle"),
    matrixSubtitle: document.getElementById("med-matrix-subtitle"),
    btnReload: document.getElementById("btn-med-reload"),
    btnToggleFilters: document.getElementById("btn-med-toggle-filters"),
    btnSortOrder: document.getElementById("btn-med-sort-order"),
    btnExportCsv: document.getElementById("btn-med-export-csv"),

    filterQuery: document.getElementById("med-filter-query"),
    filterCategory: document.getElementById("med-filter-category"),
    optPriceOnly: document.getElementById("med-opt-price-only"),
    filterDateFrom: document.getElementById("med-filter-date-from"),
    filterDateTo: document.getElementById("med-filter-date-to"),
    optVariants: document.getElementById("med-opt-variants"),
    optMulti: document.getElementById("med-opt-multi"),
    btnFilterReset: document.getElementById("btn-med-filter-reset"),

    selectionInfo: document.getElementById("med-selection-info"),
    btnSelectAll: document.getElementById("btn-med-select-all"),
    btnSelectMeds: document.getElementById("btn-med-select-meds"),
    btnSelectNone: document.getElementById("btn-med-select-none"),
    medList: document.getElementById("med-list"),

    sumMeds: document.getElementById("med-sum-meds"),
    sumRx: document.getElementById("med-sum-rx"),
    sumPrice: document.getElementById("med-sum-price"),

    matrixWrap: document.getElementById("med-matrix-wrap"),
    cellDetail: document.getElementById("med-cell-detail"),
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

  function formatPrice(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "–";
    return Number(val).toLocaleString("de-DE", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }) + " €";
  }

  async function fetchMatrix() {
    const params = new URLSearchParams();
    params.set("group_variants", els.optVariants && els.optVariants.checked ? "true" : "false");
    if (els.filterDateFrom && els.filterDateFrom.value) {
      params.set("date_from", els.filterDateFrom.value);
    }
    if (els.filterDateTo && els.filterDateTo.value) {
      params.set("date_to", els.filterDateTo.value);
    }

    shell().setStatus("working", "Lade Medikamente …");
    try {
      const data = await shell().apiJson(`/api/aerzte/medication-matrix?${params.toString()}`);
      state.data = data;
      state.loadedOnce = true;

      if (els.navBadge) {
        els.navBadge.textContent = String(data.summary?.all_unique_medications ?? data.rows?.length ?? 0);
      }

      if (state.selectedMeds !== null) {
        const validSet = new Set((data.rows || []).map((r) => r.medication));
        const pruned = new Set([...state.selectedMeds].filter((m) => validSet.has(m)));
        state.selectedMeds = pruned.size > 0 ? pruned : null;
      }

      populateCategoryFilter(data.categories || []);
      renderAll();
      shell().setStatus(
        "ready",
        `Medikamente geladen: ${data.summary?.unique_medications ?? 0} Einträge aus ${data.summary?.unique_prescriptions ?? 0} Rezepten`
      );
    } catch (err) {
      shell().setStatus("error", `Medikamente konnten nicht geladen werden: ${err.message}`);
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
    const priceOnly = Boolean(els.optPriceOnly?.checked);
    const multiOnly = Boolean(els.optMulti?.checked);

    return rows.filter((row) => {
      if (cat && String(row.category || "").toLowerCase() !== cat) return false;
      if (priceOnly && !(row.price_count > 0)) return false;
      if (multiOnly && (row.prescription_count || 0) < 2) return false;
      if (q) {
        const hay = [
          row.medication,
          row.category,
          ...(row.raw_names || []),
          ...(row.pzn_list || []),
        ]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function getMatrixRows(catalogRows) {
    if (state.selectedMeds === null) return catalogRows;
    return catalogRows.filter((r) => state.selectedMeds.has(r.medication));
  }

  function getVisibleColumns(matrixRows) {
    const allCols = state.data?.columns || [];
    const activeColIds = new Set();
    for (const r of matrixRows) {
      for (const colId of Object.keys(r.cells || {})) {
        activeColIds.add(colId);
      }
    }
    const cols = allCols.filter((c) => activeColIds.has(c.col_id));
    return state.newestFirst ? [...cols].reverse() : cols;
  }

  function renderAll() {
    const catalogRows = getFilteredCatalogRows();
    const matrixRows = getMatrixRows(catalogRows);
    const columns = getVisibleColumns(matrixRows);

    renderMedList(catalogRows);
    renderSummary(matrixRows, columns);
    renderMatrix(matrixRows, columns);
  }

  function renderSummary(matrixRows, columns) {
    let totalPrice = 0;
    for (const r of matrixRows) {
      if (typeof r.total_price === "number") totalPrice += r.total_price;
    }
    if (els.sumMeds) els.sumMeds.textContent = String(matrixRows.length);
    if (els.sumRx) els.sumRx.textContent = String(columns.length);
    if (els.sumPrice) els.sumPrice.textContent = formatPrice(totalPrice);

    if (els.selectionInfo) {
      if (state.selectedMeds === null) {
        els.selectionInfo.textContent = `Alle ${matrixRows.length} aktiv`;
      } else {
        els.selectionInfo.textContent = `${matrixRows.length} ausgewählt`;
      }
    }
    if (els.matrixSubtitle) {
      els.matrixSubtitle.textContent = `Y = Medikament (${matrixRows.length}) · X = Zeit / Rezepte (${columns.length}) · Zelle = Menge & Preis`;
    }
  }

  function renderMedList(catalogRows) {
    if (!els.medList) return;
    if (!catalogRows.length) {
      els.medList.innerHTML = `<div class="empty-state">Keine Medikamente für den aktuellen Filter gefunden.</div>`;
      return;
    }

    const byCat = new Map();
    for (const row of catalogRows) {
      const cat = row.category || "Medikament";
      if (!byCat.has(cat)) byCat.set(cat, []);
      byCat.get(cat).push(row);
    }

    const parts = [];
    for (const [cat, rows] of byCat.entries()) {
      const collapsed = state.collapsedListCats.has(cat);
      parts.push(`
        <div class="lab-cat-group">
          <button type="button" class="lab-cat-header" data-med-list-cat="${escapeHtml(cat)}">
            <span>${collapsed ? "▸" : "▾"} ${escapeHtml(cat)}</span>
            <span class="nav-badge">${rows.length}</span>
          </button>
          <div class="lab-cat-items" ${collapsed ? "hidden" : ""}>
      `);
      for (const r of rows) {
        const checked = state.selectedMeds === null || state.selectedMeds.has(r.medication);
        const priceBadge = r.total_price !== null ? formatPrice(r.total_price) : "";
        parts.push(`
          <label class="lab-param-item ${checked ? "is-selected" : ""}">
            <input type="checkbox" data-med-check="${escapeHtml(r.medication)}" ${checked ? "checked" : ""} />
            <span class="lab-param-main">
              <span class="lab-param-name">${escapeHtml(r.medication)}</span>
              <span class="lab-param-meta">${r.prescription_count}× Rezept${priceBadge ? ` · ${escapeHtml(priceBadge)}` : ""}</span>
            </span>
          </label>
        `);
      }
      parts.push(`</div></div>`);
    }
    els.medList.innerHTML = parts.join("");
  }

  function renderMatrix(matrixRows, columns) {
    if (!els.matrixWrap) return;
    if (!matrixRows.length || !columns.length) {
      els.matrixWrap.innerHTML = `<div class="empty-state">Keine Daten für die aktuelle Auswahl. Passe links die Filter oder den Zeitraum an.</div>`;
      return;
    }

    const byCat = new Map();
    for (const row of matrixRows) {
      const cat = row.category || "Medikament";
      if (!byCat.has(cat)) byCat.set(cat, []);
      byCat.get(cat).push(row);
    }

    const headCols = columns
      .map((col) => {
        const dateTxt = col.date ? formatDate(col.date) : "Ohne Datum";
        const sub = col.issuer ? col.issuer : col.doc_title || col.doc_filename || "";
        const shortSub = sub.length > 18 ? `${sub.slice(0, 17)}…` : sub;
        const title = [dateTxt, col.issuer, col.doc_filename, col.has_price ? `Summe: ${formatPrice(col.total_price)}` : ""]
          .filter(Boolean)
          .join(" · ");
        return `
          <th class="lab-col-date" title="${escapeHtml(title)}">
            <a class="lab-date-link" href="/api/aerzte/documents/${encodeURIComponent(col.doc_id)}/file" target="_blank" rel="noopener">
              <span class="lab-date-main">${escapeHtml(dateTxt)}</span>
              ${shortSub ? `<span class="lab-date-sub">${escapeHtml(shortSub)}</span>` : ""}
            </a>
          </th>
        `;
      })
      .join("");

    const bodyParts = [];
    for (const [cat, rows] of byCat.entries()) {
      const collapsed = state.collapsedMatrixCats.has(cat);
      bodyParts.push(`
        <tr class="lab-matrix-cat-row" data-med-matrix-cat="${escapeHtml(cat)}">
          <td class="lab-sticky-col" colspan="${columns.length + 2}">
            <span class="lab-cat-toggle">${collapsed ? "▸" : "▾"}</span>
            <strong>${escapeHtml(cat)}</strong>
            <span class="subtitle">(${rows.length})</span>
          </td>
        </tr>
      `);
      if (collapsed) continue;

      for (const row of rows) {
        const sumTxt = row.total_price !== null ? formatPrice(row.total_price) : "–";
        const cellsHtml = columns
          .map((col) => {
            const cell = row.cells[col.col_id];
            if (!cell) return `<td class="lab-cell lab-cell-empty">·</td>`;
            const key = `${row.medication}__${col.col_id}`;
            const isActive = state.activeCellKey === key;
            const qtyLine = escapeHtml(cell.quantity_label || `${cell.quantity}×`);
            const priceLine = cell.price !== null && cell.price !== undefined ? escapeHtml(formatPrice(cell.price)) : "–";
            return `
              <td class="lab-cell lab-cell-filled ${isActive ? "is-active" : ""}" data-med-name="${escapeHtml(row.medication)}" data-col-id="${escapeHtml(col.col_id)}">
                <div class="med-cell-qty">${qtyLine}</div>
                <div class="med-cell-price">${priceLine}</div>
              </td>
            `;
          })
          .join("");

        bodyParts.push(`
          <tr class="lab-matrix-row">
            <th class="lab-sticky-col lab-row-header" title="${escapeHtml(row.medication)}">
              <div class="lab-row-name">${escapeHtml(row.medication)}</div>
              <div class="lab-row-meta">${row.prescription_count}× · ${row.total_quantity} Stk/OP</div>
            </th>
            <td class="lab-cell lab-cell-ref" title="Gesamtsumme erkannter Preise">${escapeHtml(sumTxt)}</td>
            ${cellsHtml}
          </tr>
        `);
      }
    }

    els.matrixWrap.innerHTML = `
      <table class="lab-matrix-table med-matrix-table">
        <thead>
          <tr>
            <th class="lab-sticky-col lab-corner-col">Medikament</th>
            <th class="lab-col-ref">Summe €</th>
            ${headCols}
          </tr>
        </thead>
        <tbody>
          ${bodyParts.join("")}
        </tbody>
      </table>
    `;
  }

  function showCellDetail(medName, colId) {
    if (!els.cellDetail || !state.data) return;
    const row = (state.data.rows || []).find((r) => r.medication === medName);
    const col = (state.data.columns || []).find((c) => c.col_id === colId);
    const cell = row?.cells?.[colId];
    if (!row || !cell) return;

    state.activeCellKey = `${medName}__${colId}`;
    // Highlight active cell
    if (els.matrixWrap) {
      els.matrixWrap.querySelectorAll(".lab-cell.is-active").forEach((el) => el.classList.remove("is-active"));
      const td = els.matrixWrap.querySelector(
        `td[data-med-name="${CSS.escape(medName)}"][data-col-id="${CSS.escape(colId)}"]`
      );
      if (td) td.classList.add("is-active");
    }

    const first = cell.items?.[0] || {};
    const details = [
      `<strong>${escapeHtml(row.medication)}</strong>`,
      `<span>Datum: <strong>${escapeHtml(formatDate(cell.date))}</strong></span>`,
      `<span>Menge: <strong>${escapeHtml(cell.quantity_label)}</strong></span>`,
      `<span>Preis: <strong>${escapeHtml(formatPrice(cell.price))}</strong></span>`,
    ];
    if (first.pzn) details.push(`<span>PZN: <code>${escapeHtml(first.pzn)}</code></span>`);
    if (first.dosage) details.push(`<span>Dosierung: ${escapeHtml(first.dosage)}</span>`);
    if (col?.issuer || first.issuer) details.push(`<span>Arzt: ${escapeHtml(col?.issuer || first.issuer)}</span>`);
    if (cell.doc_id) {
      details.push(
        `<a class="btn btn-secondary btn-xs" href="/api/aerzte/documents/${encodeURIComponent(cell.doc_id)}/file" target="_blank" rel="noopener">Rezept öffnen (${escapeHtml(col?.doc_filename || "PDF")})</a>`
      );
    }
    els.cellDetail.innerHTML = `<div class="lab-cell-detail-row">${details.join(" · ")}</div>`;
  }

  function exportCsv() {
    const catalogRows = getFilteredCatalogRows();
    const matrixRows = getMatrixRows(catalogRows);
    const columns = getVisibleColumns(matrixRows);
    if (!matrixRows.length || !columns.length) return;

    const csvEscape = (v) => {
      const s = String(v ?? "");
      if (s.includes(";") || s.includes('"') || s.includes("\n")) {
        return `"${s.replace(/"/g, '""')}"`;
      }
      return s;
    };

    const header = [
      "Medikament",
      "Kategorie",
      "Anzahl Rezepte",
      "Summe Preis (EUR)",
      ...columns.map((c) => `${c.date || ""} (${c.doc_filename || c.doc_id})`),
    ];
    const lines = [header.map(csvEscape).join(";")];
    for (const row of matrixRows) {
      const line = [
        row.medication,
        row.category,
        row.prescription_count,
        row.total_price !== null ? String(row.total_price).replace(".", ",") : "",
        ...columns.map((c) => {
          const cell = row.cells[c.col_id];
          if (!cell) return "";
          const p = cell.price !== null && cell.price !== undefined ? formatPrice(cell.price) : "–";
          return `${cell.quantity_label} | ${p}`;
        }),
      ];
      lines.push(line.map(csvEscape).join(";"));
    }

    const blob = new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `medikamente_verlauf_${new Date().toISOString().slice(0, 10)}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  function bindEvents() {
    if (els.btnReload) {
      els.btnReload.addEventListener("click", () => fetchMatrix());
    }
    if (els.btnToggleFilters && els.workspace) {
      els.btnToggleFilters.addEventListener("click", () => {
        const wide = els.workspace.classList.toggle("workspace-lab-wide");
        els.btnToggleFilters.textContent = wide ? "▶ Filter" : "◀ Filter";
      });
    }
    if (els.btnSortOrder) {
      els.btnSortOrder.addEventListener("click", () => {
        state.newestFirst = !state.newestFirst;
        els.btnSortOrder.textContent = state.newestFirst ? "Neueste zuerst" : "Älteste zuerst";
        renderAll();
      });
    }
    if (els.btnExportCsv) {
      els.btnExportCsv.addEventListener("click", exportCsv);
    }

    const scheduleRender = () => {
      clearTimeout(state.filterTimer);
      state.filterTimer = setTimeout(() => renderAll(), 120);
    };

    if (els.filterQuery) els.filterQuery.addEventListener("input", scheduleRender);
    if (els.filterCategory) els.filterCategory.addEventListener("change", () => renderAll());
    if (els.optPriceOnly) els.optPriceOnly.addEventListener("change", () => renderAll());
    if (els.optMulti) els.optMulti.addEventListener("change", () => renderAll());
    if (els.optVariants) els.optVariants.addEventListener("change", () => fetchMatrix());
    if (els.filterDateFrom) els.filterDateFrom.addEventListener("change", () => fetchMatrix());
    if (els.filterDateTo) els.filterDateTo.addEventListener("change", () => fetchMatrix());

    if (els.btnFilterReset) {
      els.btnFilterReset.addEventListener("click", () => {
        if (els.filterQuery) els.filterQuery.value = "";
        if (els.filterCategory) els.filterCategory.value = "";
        if (els.optPriceOnly) els.optPriceOnly.checked = false;
        if (els.optMulti) els.optMulti.checked = false;
        const hadDates = Boolean(els.filterDateFrom?.value || els.filterDateTo?.value);
        if (els.filterDateFrom) els.filterDateFrom.value = "";
        if (els.filterDateTo) els.filterDateTo.value = "";
        state.selectedMeds = null;
        if (hadDates) fetchMatrix();
        else renderAll();
      });
    }

    if (els.btnSelectAll) {
      els.btnSelectAll.addEventListener("click", () => {
        state.selectedMeds = null;
        renderAll();
      });
    }
    if (els.btnSelectMeds) {
      els.btnSelectMeds.addEventListener("click", () => {
        const meds = (state.data?.rows || [])
          .filter((r) => String(r.category || "").toLowerCase() === "medikament")
          .map((r) => r.medication);
        state.selectedMeds = new Set(meds);
        renderAll();
      });
    }
    if (els.btnSelectNone) {
      els.btnSelectNone.addEventListener("click", () => {
        state.selectedMeds = new Set();
        renderAll();
      });
    }

    if (els.medList) {
      els.medList.addEventListener("click", (ev) => {
        const catBtn = ev.target.closest("[data-med-list-cat]");
        if (catBtn) {
          const cat = catBtn.getAttribute("data-med-list-cat");
          if (state.collapsedListCats.has(cat)) state.collapsedListCats.delete(cat);
          else state.collapsedListCats.add(cat);
          renderMedList(getFilteredCatalogRows());
        }
      });
      els.medList.addEventListener("change", (ev) => {
        const cb = ev.target.closest("input[data-med-check]");
        if (!cb) return;
        const med = cb.getAttribute("data-med-check");
        if (state.selectedMeds === null) {
          state.selectedMeds = new Set((state.data?.rows || []).map((r) => r.medication));
        }
        if (cb.checked) state.selectedMeds.add(med);
        else state.selectedMeds.delete(med);
        renderAll();
      });
    }

    if (els.matrixWrap) {
      els.matrixWrap.addEventListener("click", (ev) => {
        const catRow = ev.target.closest("tr[data-med-matrix-cat]");
        if (catRow) {
          const cat = catRow.getAttribute("data-med-matrix-cat");
          if (state.collapsedMatrixCats.has(cat)) state.collapsedMatrixCats.delete(cat);
          else state.collapsedMatrixCats.add(cat);
          renderAll();
          return;
        }
        const td = ev.target.closest("td[data-med-name][data-col-id]");
        if (td) {
          showCellDetail(td.getAttribute("data-med-name"), td.getAttribute("data-col-id"));
        }
      });
    }
  }

  bindEvents();

  // Preload badge count quietly on startup
  fetch("/api/aerzte/medication-matrix?group_variants=true")
    .then((r) => (r.ok ? r.json() : null))
    .then((data) => {
      if (data && els.navBadge) {
        els.navBadge.textContent = String(data.summary?.all_unique_medications ?? data.rows?.length ?? 0);
      }
    })
    .catch(() => {});

  window.HomeOfficeMedicationAnalytics = {
    onActivate() {
      if (!state.loadedOnce) {
        fetchMatrix();
      } else {
        renderAll();
      }
    },
    reload: fetchMatrix,
  };
})();

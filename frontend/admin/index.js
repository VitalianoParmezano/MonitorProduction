// Адмінка: замовлення, моделі з нормами, техпроцеси, база даних (конструктор і SQL-консоль).
import { apiGet } from "/shared/api.js";
import { renderCard } from "/shared/card.js?v=order-id";
import { createProcessEditor } from "./process-editor.js?v=model-instruction";
import { showMessage, el } from "/shared/ui.js?v=order-terms";
import { bindEnter } from "/shared/scanner.js";
import { mountOrders } from "/shared/orders.js?v=defect-events";
import { showDialog } from "/shared/dialog.js?v=action-order";

// HTTP Basic: браузер сам показує вікно входу при 401.
async function adminFetch(path, opts = {}) {
  const res = await fetch(path, opts);
  let data = null;
  const text = await res.text();
  if (text) {
    try { data = JSON.parse(text); } catch { data = text; }
  }
  if (!res.ok) {
    const detail = data && data.detail ? data.detail : `Помилка ${res.status}`;
    const err = new Error(detail);
    err.status = res.status;
    throw err;
  }
  return data;
}

const aGet = (p) => adminFetch(p);
const aPost = (p, b) => adminFetch(p, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
const aPut = (p, b) => adminFetch(p, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
const aPatch = (p, b) => adminFetch(p, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });
const aDelete = (p) => adminFetch(p, { method: "DELETE" });

const state = {
  products: [],
  batches: [],
  allOps: [],
  selectedModelId: null,
  editor: null,
  builderResult: null,
};

// --- Вкладки ---

function switchTab(name) {
  const showingOrders = name === "batches";
  document.getElementById("tab-models").classList.toggle("active", name === "models");
  document.getElementById("tab-batches").classList.toggle("active", showingOrders);
  document.getElementById("tab-db").classList.toggle("active", name === "db");
  document.getElementById("panel-models").hidden = name !== "models";
  document.getElementById("panel-batches").hidden = !showingOrders;
  document.getElementById("panel-db").hidden = name !== "db";
  document.getElementById("admin-heading").hidden = showingOrders;
  document.getElementById("admin-order-actions").hidden = !showingOrders;
  document.body.classList.toggle("admin-showing-orders", showingOrders);
}

document.getElementById("tab-models").addEventListener("click", () => switchTab("models"));
document.getElementById("tab-batches").addEventListener("click", () => switchTab("batches"));
document.getElementById("tab-db").addEventListener("click", () => switchTab("db"));

// --- Ініціалізація ---

async function init() {
  try {
    // Одразу запит до /api/admin/*, щоб браузер показав вікно входу.
    await mountOrders(document.getElementById("panel-batches"), {
      actionHost: document.getElementById("admin-order-actions"),
      getProducts: () => state.products,
      onOrdersLoaded: (orders) => {
        state.batches = orders;
        populateBatchSelects();
      },
    });
    await loadProducts();
    await loadTechOperations();
    await loadUnitBatchOptions();
    await loadBuilderOptions();
  } catch (e) {
    if (e.status === 401) {
      showMessage("Потрібна авторизація. Оновіть сторінку та введіть логін і пароль.", "err");
    } else {
      showMessage(e.message, "err");
    }
  }
}

async function loadTechOperations() {
  state.allOps = await apiGet("/api/tech-operations");
}

function opName(id) {
  const op = state.allOps.find((o) => o.id === id);
  return op ? op.name : `#${id}`;
}

init();


// --- Замовлення ---

function populateBatchSelects() {
  const uBatch = document.getElementById("u-batch");
  const qbBatch = document.getElementById("qb-batch");
  uBatch.textContent = "";
  qbBatch.textContent = "";
  const uAll = document.createElement("option");
  uAll.value = ""; uAll.textContent = "Усі";
  const qAll = document.createElement("option");
  qAll.value = ""; qAll.textContent = "Усі";
  uBatch.appendChild(uAll);
  qbBatch.appendChild(qAll);
  for (const b of state.batches) {
    const o1 = document.createElement("option");
    o1.value = String(b.id); o1.textContent = `${b.name} (ID ${b.id})`;
    const o2 = document.createElement("option");
    o2.value = String(b.id); o2.textContent = `${b.name} (ID ${b.id})`;
    uBatch.appendChild(o1);
    qbBatch.appendChild(o2);
  }
}

// --- Моделі ---

async function loadProducts() {
  state.products = await aGet("/api/admin/products");
  renderModels();
}

function renderModels() {
  const box = document.getElementById("models-list");
  box.textContent = "";
  for (const p of state.products) {
    const item = document.createElement("div");
    item.className = "list-item";
    const title = document.createElement("strong");
    title.textContent = p.name;
    const hint = document.createElement("span");
    hint.className = "hint";
    hint.textContent = ` · ${p.limits.length} норм`;
    const actions = document.createElement("div");
    actions.className = "actions";

    const selectBtn = document.createElement("button");
    selectBtn.textContent = "Техпроцес і норми";
    selectBtn.addEventListener("click", () => selectModel(p.id));

    const renameBtn = document.createElement("button");
    renameBtn.textContent = "Перейменувати";
    renameBtn.addEventListener("click", async () => {
      const result = await showDialog({
        title: "Перейменувати модель",
        action: "Зберегти",
        fields: [{ name: "name", label: "Нова назва", value: p.name, required: "" }],
      });
      const name = result?.get("name");
      if (name == null || !name.trim()) return;
      try {
        await aPut(`/api/admin/products/${p.id}`, { name: name.trim() });
        showMessage("Назву оновлено", "ok");
        await loadProducts();
      } catch (e) { showMessage(e.message, "err"); }
    });

    const delBtn = document.createElement("button");
    delBtn.textContent = "Видалити";
    delBtn.addEventListener("click", async () => {
      if (!await showDialog({ title: `Видалити модель «${p.name}»?`, action: "Видалити", danger: true })) return;
      try {
        await aDelete(`/api/admin/products/${p.id}`);
        showMessage("Модель видалено", "ok");
        if (state.selectedModelId === p.id) state.selectedModelId = null;
        await loadProducts();
        hideEditor();
      } catch (e) { showMessage(e.message, "err"); }
    });

    actions.append(selectBtn, renameBtn, delBtn);
    item.append(title, hint, actions);
    box.appendChild(item);
  }
}

function hideEditor() {
  document.getElementById("editor-card").hidden = true;
  document.getElementById("norms-card").hidden = true;
  document.getElementById("models-list").scrollIntoView();
}

// Інструкції (PDF) до техоперацій моделі: завантаження й видалення з редактора.
// Один файл на пару «модель + техоперація», тому повторне завантаження замінює його.
function instructionHandlers() {
  return {
    async onUploadInstruction(opId, file) {
      const fd = new FormData();
      fd.append("file", file);
      const res = await adminFetch(
        `/api/admin/products/${state.selectedModelId}/operations/${opId}/instruction`,
        { method: "POST", body: fd },
      );
      showMessage("Інструкцію збережено", "ok");
      return res;
    },
    async onDeleteInstruction(opId) {
      const ok = await showDialog({
        title: `Прибрати інструкцію техоперації «${opName(opId)}»?`,
        action: "Прибрати",
        danger: true,
      });
      if (!ok) return false;
      await aDelete(`/api/admin/products/${state.selectedModelId}/operations/${opId}/instruction`);
      showMessage("Інструкцію прибрано", "ok");
      return true;
    },
  };
}

async function selectModel(id) {
  state.selectedModelId = id;
  const product = state.products.find((p) => p.id === id);
  if (!product) return;
  document.getElementById("editor-title").textContent = `Техпроцес моделі: ${product.name}`;
  document.getElementById("editor-card").hidden = false;
  document.getElementById("norms-card").hidden = false;

  // Попередження, якщо в моделі вже є замовлення.
  const hasBatches = state.batches.some((b) => b.id_product === id);
  const warn = document.getElementById("pe-warning");
  if (hasBatches) {
    const ids = state.batches.filter((b) => b.id_product === id).map((b) => b.id).join(", №");
    warn.textContent = `Зміна вплине на замовлення з ID ${ids}. Кількість «готових» може змінитися.`;
    warn.hidden = false;
  } else {
    warn.hidden = true;
  }

  try {
    const proc = await aGet(`/api/admin/products/${id}/process`);
    state.editor = createProcessEditor(
      document.getElementById("process-editor"),
      state.allOps,
      instructionHandlers(),
    );
    state.editor.setOperations(proc.operations);
    state.editor.setInstructions(proc.instructions || []);
    renderNormsForm(product);
  } catch (e) {
    showMessage(e.message, "err");
  }
}

// Зберегти техпроцес
document.getElementById("pe-save").addEventListener("click", async () => {
  if (!state.editor || !state.selectedModelId) return;
  const operations = state.editor.getOperations();
  if (operations.length === 0) {
    showMessage("Техпроцес має містити хоча б одну техоперацію", "err");
    return;
  }
  try {
    await aPut(`/api/admin/products/${state.selectedModelId}/process`, { operations });
    showMessage("Техпроцес збережено", "ok");
    await loadProducts();
    await selectModel(state.selectedModelId);
  } catch (e) {
    showMessage(e.message, "err");
  }
});

// Скопіювати з іншої моделі
document.getElementById("pe-copy").addEventListener("click", () => {
  const sel = document.getElementById("pe-copy-select");
  const applyBtn = document.getElementById("pe-copy-apply");
  sel.textContent = "";
  for (const p of state.products) {
    if (p.id === state.selectedModelId) continue;
    const opt = document.createElement("option");
    opt.value = String(p.id);
    opt.textContent = p.name;
    sel.appendChild(opt);
  }
  sel.hidden = false;
  applyBtn.hidden = false;
});

document.getElementById("pe-copy-apply").addEventListener("click", async () => {
  const id = parseInt(document.getElementById("pe-copy-select").value, 10);
  if (!id) return;
  try {
    const proc = await aGet(`/api/admin/products/${id}/process`);
    if (state.editor) state.editor.setOperations(proc.operations);
    document.getElementById("pe-copy-select").hidden = true;
    document.getElementById("pe-copy-apply").hidden = true;
  } catch (e) {
    showMessage(e.message, "err");
  }
});


// --- Норми моделі ---

function processNumericCharacteristics() {
  const ops = state.editor ? state.editor.getOperations() : [];
  const result = [];
  for (const opId of ops) {
    const op = state.allOps.find((o) => o.id === opId);
    if (!op) continue;
    for (const c of op.characteristics) {
      if (c.unit) result.push({ opId, opName: op.name, id: c.id, name: c.name, unit: c.unit });
    }
  }
  return result;
}

function renderNormsForm(product) {
  const box = document.getElementById("norms-form");
  box.textContent = "";
  const chars = processNumericCharacteristics();
  if (chars.length === 0) {
    box.appendChild(el("p", { class: "hint", text: "Немає числових характеристик у техпроцесі" }));
    return;
  }
  const limitMap = {};
  for (const l of product.limits) limitMap[l.id_characteristic] = l;

  for (const c of chars) {
    const wrap = el("div", { class: "card", style: "padding:10px" });
    wrap.appendChild(el("strong", { text: `${c.opName} — ${c.name} (${c.unit})` }));
    const row = el("div", { class: "row" });
    const minInput = el("input", { type: "number", step: "any", min: "0", placeholder: "Мін." });
    const maxInput = el("input", { type: "number", step: "any", min: "0", placeholder: "Макс." });
    minInput.dataset.characteristic = String(c.id);
    maxInput.dataset.characteristic = String(c.id);
    const lim = limitMap[c.id];
    if (lim) {
      if (lim.min_value != null) minInput.value = lim.min_value;
      if (lim.max_value != null) maxInput.value = lim.max_value;
    }
    row.append(minInput, maxInput);
    wrap.appendChild(row);
    if (!lim) {
      wrap.appendChild(el("span", { class: "hint", text: "норму не задано" }));
    }
    box.appendChild(wrap);
  }
}

document.getElementById("norms-save").addEventListener("click", async () => {
  if (!state.selectedModelId) return;
  const box = document.getElementById("norms-form");
  const limits = [];
  for (const input of box.querySelectorAll("input[placeholder='Мін.']")) {
    const id = parseInt(input.dataset.characteristic, 10);
    const maxInput = box.querySelector(`input[placeholder='Макс.'][data-characteristic='${id}']`);
    const min = input.value === "" ? null : parseFloat(input.value);
    const max = maxInput && maxInput.value !== "" ? parseFloat(maxInput.value) : null;
    if (min != null && max != null && min > max) {
      showMessage("Мінімум не може бути більшим за максимум", "err");
      return;
    }
    limits.push({ id_characteristic: id, min_value: min, max_value: max });
  }
  try {
    await aPut(`/api/admin/products/${state.selectedModelId}`, { limits });
    showMessage("Норми збережено", "ok");
    await loadProducts();
    await selectModel(state.selectedModelId);
  } catch (e) {
    showMessage(e.message, "err");
  }
});

// --- Створення моделі ---

document.getElementById("m-save").addEventListener("click", async () => {
  const name = document.getElementById("m-name").value.trim();
  if (!name) { showMessage("Введіть назву моделі", "err"); return; }
  const fileInput = document.getElementById("m-datasheet");
  try {
    const created = await aPost("/api/admin/products", { name, limits: [] });
    if (fileInput.files.length > 0) {
      const fd = new FormData();
      fd.append("file", fileInput.files[0]);
      await adminFetch(`/api/admin/products/${created.id}/datasheet`, { method: "POST", body: fd });
    }
    showMessage("Модель створено", "ok");
    document.getElementById("m-name").value = "";
    fileInput.value = "";
    await loadProducts();
  } catch (e) {
    showMessage(e.message, "err");
  }
});

document.getElementById("m-reset").addEventListener("click", () => {
  document.getElementById("m-name").value = "";
  document.getElementById("m-datasheet").value = "";
});


// --- База даних: світильники ---

function loadUnitBatchOptions() {
  populateBatchSelects();
}

function loadBuilderOptions() {
  const prodSel = document.getElementById("qb-product");
  prodSel.textContent = "";
  const pAll = document.createElement("option");
  pAll.value = ""; pAll.textContent = "Усі";
  prodSel.appendChild(pAll);
  for (const p of state.products) {
    const o = document.createElement("option");
    o.value = String(p.id);
    o.textContent = p.name;
    prodSel.appendChild(o);
  }

  const charSel = document.getElementById("qb-char");
  charSel.textContent = "";
  for (const op of state.allOps) {
    for (const c of op.characteristics) {
      if (!c.unit) continue;
      const o = document.createElement("option");
      o.value = String(c.id);
      o.textContent = `${op.name} — ${c.name} (${c.unit})`;
      charSel.appendChild(o);
    }
  }

  const opSel = document.getElementById("qb-op");
  opSel.textContent = "";
  for (const op of state.allOps) {
    const o = document.createElement("option");
    o.value = String(op.id);
    o.textContent = op.name;
    opSel.appendChild(o);
  }
}

async function loadUnits() {
  const q = document.getElementById("u-q").value.trim();
  const id_batch = document.getElementById("u-batch").value;
  const only_failed = document.getElementById("u-failed").checked;
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (id_batch) params.set("id_batch", id_batch);
  if (only_failed) params.set("only_failed", "true");
  params.set("page", "1");
  const data = await aGet(`/api/admin/units?${params}`);
  renderUnits(data.items);
}

function renderUnits(items) {
  const tbody = document.getElementById("u-body");
  tbody.textContent = "";
  for (const u of items) {
    const tr = document.createElement("tr");
    tr.appendChild(el("td", { text: u.barcode }));
    tr.appendChild(el("td", { text: u.driver_barcode || "—" }));
    tr.appendChild(el("td", { text: u.batch_name }));
    tr.appendChild(el("td", { text: u.has_defect ? "так" : "" }));
    const actions = el("td");
    const openBtn = el("button", { text: "Відкрити" });
    openBtn.addEventListener("click", () => showUnitCard(u.barcode));
    const delBtn = el("button", { text: "Видалити" });
    delBtn.addEventListener("click", async () => {
      if (!await showDialog({
        title: `Буде видалено світильник ${u.barcode}, усі його результати та фото.`,
        action: "Видалити", danger: true,
      })) return;
      try {
        await aDelete(`/api/admin/units/${encodeURIComponent(u.barcode)}`);
        showMessage("Видалено", "ok");
        await loadUnits();
      } catch (e) {
        showMessage(e.message, "err");
      }
    });
    actions.append(openBtn, delBtn);
    tr.appendChild(actions);
    tbody.appendChild(tr);
  }
}

async function showUnitCard(barcode) {
  const box = document.getElementById("db-card");
  try {
    const card = await apiGet(`/api/units/${encodeURIComponent(barcode)}`);
    renderCard(card, box);

    const ctrl = el("div", { class: "card" });
    ctrl.appendChild(el("h3", { text: "Редагування" }));

    const editBarcode = el("button", { text: "Змінити штрихкод" });
    editBarcode.addEventListener("click", async () => {
      const result = await showDialog({
        title: "Змінити штрихкод",
        action: "Зберегти",
        fields: [{ name: "barcode", label: "Новий штрихкод", value: card.barcode, required: "" }],
      });
      const nb = result?.get("barcode");
      if (nb == null || !nb.trim()) return;
      try {
        await aPatch(`/api/admin/units/${encodeURIComponent(card.barcode)}`, { barcode: nb.trim() });
        showMessage("Штрихкод оновлено", "ok");
        await showUnitCard(nb.trim());
      } catch (e) { showMessage(e.message, "err"); }
    });

    const editDriver = el("button", { text: "Змінити штрихкод драйвера" });
    editDriver.addEventListener("click", async () => {
      const result = await showDialog({
        title: "Змінити штрихкод драйвера",
        action: "Зберегти",
        fields: [{ name: "barcode", label: "Штрихкод драйвера", required: "" }],
      });
      const drv = result?.get("barcode");
      if (drv == null || !drv.trim()) return;
      try {
        await aPut(`/api/admin/units/${encodeURIComponent(card.barcode)}/driver`, { value_text: drv.trim() });
        showMessage("Драйвер оновлено", "ok");
        await showUnitCard(card.barcode);
      } catch (e) { showMessage(e.message, "err"); }
    });

    const delBtn = el("button", { text: "Видалити світильник", class: "danger" });
    delBtn.addEventListener("click", async () => {
      if (!await showDialog({
        title: `Буде видалено світильник ${card.barcode}, усі його результати та фото.`,
        action: "Видалити світильник", danger: true,
      })) return;
      try {
        await aDelete(`/api/admin/units/${encodeURIComponent(card.barcode)}`);
        box.textContent = "";
        showMessage("Видалено", "ok");
        await loadUnits();
      } catch (e) { showMessage(e.message, "err"); }
    });

    ctrl.append(el("div", { class: "row" }, [editBarcode, editDriver, delBtn]));
    box.appendChild(ctrl);
  } catch (e) {
    box.textContent = "";
    showMessage(e.message, "err");
  }
}

document.getElementById("db-find").addEventListener("click", () => {
  const barcode = document.getElementById("db-barcode").value.trim();
  if (!barcode) { showMessage("Відскануйте штрихкод", "err"); return; }
  showUnitCard(barcode);
});
bindEnter(document.getElementById("db-barcode"), () => document.getElementById("db-find").click());

document.getElementById("u-apply").addEventListener("click", () => {
  loadUnits().catch((e) => showMessage(e.message, "err"));
});


// --- Конструктор запитів і SQL-консоль ---

function renderTableResult(res, container) {
  container.textContent = "";
  if (!res.columns || res.columns.length === 0) {
    container.textContent = "Немає даних";
    return;
  }
  const table = el("table");
  const thead = el("thead");
  const htr = el("tr");
  for (const col of res.columns) htr.appendChild(el("th", { text: col }));
  thead.appendChild(htr);
  table.appendChild(thead);
  const tbody = el("tbody");
  for (const row of res.rows) {
    const r = el("tr");
    for (const v of row) r.appendChild(el("td", { text: v == null ? "" : String(v) }));
    tbody.appendChild(r);
  }
  table.appendChild(tbody);
  container.appendChild(table);
}

function downloadCsv(res) {
  const lines = [res.columns.join(",")];
  for (const row of res.rows) {
    lines.push(
      row
        .map((v) => {
          const s = v == null ? "" : String(v);
          return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
        })
        .join(",")
    );
  }
  const blob = new Blob(["\uFEFF" + lines.join("\n")], { type: "text/csv;charset=utf-8" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "query.csv";
  a.click();
  URL.revokeObjectURL(a.href);
}

document.getElementById("qb-run").addEventListener("click", async () => {
  const body = {
    id_product: parseInt(document.getElementById("qb-product").value, 10) || null,
    id_batch: parseInt(document.getElementById("qb-batch").value, 10) || null,
    id_characteristic: parseInt(document.getElementById("qb-char").value, 10) || null,
    condition: document.getElementById("qb-cond").value,
    id_tech_operation: parseInt(document.getElementById("qb-op").value, 10) || null,
    value: document.getElementById("qb-value").value === "" ? null : parseFloat(document.getElementById("qb-value").value),
  };
  try {
    const res = await aPost("/api/admin/query/builder", body);
    state.builderResult = res;
    renderTableResult(res, document.getElementById("qb-result"));
  } catch (e) {
    showMessage(e.message, "err");
  }
});

document.getElementById("qb-csv").addEventListener("click", () => {
  if (!state.builderResult) {
    showMessage("Спершу виконайте запит", "err");
    return;
  }
  downloadCsv(state.builderResult);
});

document.getElementById("sql-run").addEventListener("click", async () => {
  const sql = document.getElementById("sql-input").value.trim();
  if (!sql) {
    showMessage("Введіть SQL-запит", "err");
    return;
  }
  try {
    const res = await aPost("/api/admin/query/sql", { sql });
    renderTableResult(res, document.getElementById("sql-result"));
  } catch (e) {
    showMessage(e.message, "err");
  }
});






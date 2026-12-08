// Вікно «Сервісний режим»: робота з партіями (створення, відкриття, закриття, редагування).
import { showMessage, el } from "/shared/ui.js";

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
const aPatch = (p, b) => adminFetch(p, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) });

const state = { batches: [], products: [] };

async function loadProducts() {
  state.products = await aGet("/api/admin/products");
}

function populateModelSelect() {
  const sel = document.getElementById("nb-model");
  sel.textContent = "";
  for (const p of state.products) {
    const opt = document.createElement("option");
    opt.value = String(p.id);
    opt.textContent = p.name;
    sel.appendChild(opt);
  }
}

async function loadBatches() {
  state.batches = await aGet("/api/admin/batches");
  renderCurrentBanner();
  renderBatches();
}

function renderCurrentBanner() {
  const box = document.getElementById("current-banner");
  const open = state.batches.find((b) => b.status === "open");
  if (!open) {
    box.textContent = "Партію не відкрито";
    return;
  }
  box.textContent = `Партія №${open.id} — ${open.name} · модель ${open.product_name} · ` +
    `готово ${open.done} / не відповідає нормам ${open.with_defect} / розпочато ${open.started} / план ${open.planned_qty}`;
}

function renderBatches() {
  const tbody = document.getElementById("batches-body");
  tbody.textContent = "";
  for (const b of state.batches) {
    const tr = document.createElement("tr");
    tr.appendChild(el("td", { text: String(b.id) }));
    tr.appendChild(el("td", { text: b.name }));
    tr.appendChild(el("td", { text: b.product_name }));
    tr.appendChild(el("td", { text: b.status === "open" ? "відкрита" : "закрита" }));
    tr.appendChild(el("td", { text: String(b.planned_qty) }));
    tr.appendChild(el("td", { text: String(b.started) }));
    tr.appendChild(el("td", { text: String(b.done) }));
    tr.appendChild(el("td", { text: String(b.with_defect) }));

    const actions = el("td");
    if (b.status !== "open") {
      const openBtn = el("button", { text: "Зробити поточною" });
      openBtn.addEventListener("click", async () => {
        if (!confirm(`Зробити поточною партію №${b.id} — ${b.name}?`)) return;
        try { await aPost(`/api/admin/batches/${b.id}/open`); showMessage("Партію відкрито", "ok"); await loadBatches(); }
        catch (e) { showMessage(e.message, "err"); }
      });
      actions.appendChild(openBtn);
    }
    const editBtn = el("button", { text: "Редагувати" });
    editBtn.addEventListener("click", () => editBatch(b));
    actions.appendChild(editBtn);
    tr.appendChild(actions);
    tbody.appendChild(tr);
  }
}

async function editBatch(b) {
  const name = prompt("Назва партії", b.name);
  if (name == null) return;
  const plan = prompt("План", String(b.planned_qty));
  if (plan == null) return;
  const planned = parseInt(plan, 10);
  if (!Number.isFinite(planned) || planned < 0) { showMessage("План має бути ≥ 0", "err"); return; }
  const notes = prompt("Примітки", b.notes || "");
  if (notes == null) return;
  try {
    await aPatch(`/api/admin/batches/${b.id}`, { name, planned_qty: planned, notes });
    showMessage("Партію оновлено", "ok");
    await loadBatches();
  } catch (e) {
    showMessage(e.message, "err");
  }
}

document.getElementById("new-batch-btn").addEventListener("click", () => {
  document.getElementById("new-batch-form").hidden = false;
  populateModelSelect();
});
document.getElementById("nb-cancel").addEventListener("click", () => {
  document.getElementById("new-batch-form").hidden = true;
});

document.getElementById("nb-create").addEventListener("click", async () => {
  const name = document.getElementById("nb-name").value.trim();
  const id_product = parseInt(document.getElementById("nb-model").value, 10);
  const planned_qty = parseInt(document.getElementById("nb-plan").value, 10);
  const notes = document.getElementById("nb-notes").value.trim() || null;
  if (!name) { showMessage("Введіть назву партії", "err"); return; }
  if (!id_product) { showMessage("Оберіть модель", "err"); return; }
  if (!Number.isFinite(planned_qty) || planned_qty < 0) { showMessage("План має бути ≥ 0", "err"); return; }
  try {
    await aPost("/api/admin/batches", { name, id_product, planned_qty, notes });
    document.getElementById("new-batch-form").hidden = true;
    document.getElementById("nb-name").value = "";
    document.getElementById("nb-plan").value = "";
    document.getElementById("nb-notes").value = "";
    showMessage("Партію створено", "ok");
    await loadBatches();
  } catch (e) {
    showMessage(e.message, "err");
  }
});

document.getElementById("close-batch-btn").addEventListener("click", async () => {
  if (!confirm("Закрити поточну партію?")) return;
  try {
    await aPost("/api/admin/batches/close");
    showMessage("Партію закрито", "ok");
    await loadBatches();
  } catch (e) {
    showMessage(e.message, "err");
  }
});

async function init() {
  try {
    await loadBatches();
    await loadProducts();
  } catch (e) {
    if (e.status === 401) {
      showMessage("Потрібна авторизація. Оновіть сторінку та введіть логін і пароль.", "err");
    } else {
      showMessage(e.message, "err");
    }
  }
}

init();
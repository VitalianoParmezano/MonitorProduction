import { apiGet, apiPost, apiPatch } from "./api.js";
import { showMessage, el } from "./ui.js?v=order-terms";
import { showDialog } from "./dialog.js?v=action-order";

const progressFormat = new Intl.NumberFormat("uk-UA", { style: "percent", maximumFractionDigits: 1 });

function formatCompletion(order) {
  return order.planned_qty > 0 ? progressFormat.format(order.done / order.planned_qty) : "—";
}

export async function mountOrders(panel, { actionHost, getProducts, onOrdersLoaded = () => {} } = {}) {
  const response = await fetch("/shared/orders-panel.html?v=order-table");
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  panel.innerHTML = await response.text();

  const find = (id) => panel.querySelector(`#${id}`);
  const closeButton = find("close-batch-btn");
  let batches = [];
  let products = [];
  const availableProducts = getProducts ?? (() => products);

  function populateModelSelect() {
    const sel = find("nb-model");
    sel.textContent = "";
    for (const p of availableProducts()) {
      const opt = document.createElement("option");
      opt.value = String(p.id);
      opt.textContent = p.name;
      sel.appendChild(opt);
    }
  }

  async function loadBatches() {
    batches = await apiGet("/api/admin/batches");
    renderCurrentBanner();
    renderBatches();
    onOrdersLoaded(batches);
  }

  function renderCurrentBanner() {
    const box = find("current-banner");
    const percent = find("current-percent");
    const open = batches.find((b) => b.status === "open");
    closeButton.hidden = !open;
    const progress = open?.planned_qty > 0 ? open.done / open.planned_qty : null;
    box.parentElement.style.setProperty("--order-progress", `${Math.min(progress ?? 0, 1) * 100}%`);
    percent.hidden = !open;
    percent.textContent = open ? formatCompletion(open) : "";
    percent.title = progress === null ? "План дорівнює нулю" : "Готово від плану";
    if (!open) {
      box.textContent = "Не встановлено поточного замовлення";
      return;
    }
    box.textContent = `${open.name} (ID ${open.id}) · модель ${open.product_name} · ` +
      `План ${open.planned_qty} / Хід ${open.started} / Збій ${open.with_defect} / Факт ${open.done}`;
  }

  function renderBatches() {
    const tbody = find("batches-body");
    const headings = panel.querySelectorAll(".orders-table th");
    tbody.textContent = "";
    for (const b of batches) {
      const completed = b.done === b.planned_qty;
      const tr = document.createElement("tr");
      tr.setAttribute("role", "row");
      tr.classList.toggle("order-completed", completed);
      tr.appendChild(el("td", { text: String(b.id) }));
      tr.appendChild(el("td", { text: b.name }));
      tr.appendChild(el("td", { text: b.product_name }));
      tr.appendChild(el("td", { text: String(b.planned_qty) }));
      tr.appendChild(el("td", { text: String(b.started) }));
      tr.appendChild(el("td", { text: String(b.with_defect) }));
      tr.appendChild(el("td", { text: String(b.done) }));
      tr.appendChild(el("td", { class: "order-note", text: b.notes?.trim() ? b.notes : "—" }));
      tr.appendChild(el("td", { class: "order-status", text: formatCompletion(b) }));

      const actions = el("td", { class: "order-actions" });
      if (b.status !== "open") {
        const openBtn = el("button", { class: "order-activate", text: "Зробити поточним" });
        openBtn.addEventListener("click", async () => {
          if (!await showDialog({ title: `Зробити поточним «${b.name}» (ID ${b.id})?`, action: "Зробити поточним" })) return;
          try { await apiPost(`/api/admin/batches/${b.id}/open`); showMessage("Замовлення відкрито", "ok"); await loadBatches(); }
          catch (e) { showMessage(e.message, "err"); }
        });
        actions.appendChild(openBtn);
      }
      const editBtn = el("button", { class: "order-edit", text: "Редагувати" });
      editBtn.addEventListener("click", () => editBatch(b));
      actions.appendChild(editBtn);
      tr.appendChild(actions);
      for (const [index, cell] of Array.from(tr.cells).entries()) {
        cell.setAttribute("role", "cell");
        cell.dataset.label = headings[index].textContent;
      }
      tbody.appendChild(tr);
    }
  }

  async function editBatch(b) {
    const result = await showDialog({
      title: "Редагувати замовлення",
      action: "Зберегти",
      fields: [
        { name: "name", label: "Назва замовлення", value: b.name, required: "" },
        { name: "plan", label: "План", value: b.planned_qty, type: "number", min: "0", step: "1", required: "" },
        { name: "notes", label: "Примітка", value: b.notes ?? "" },
      ],
    });
    if (!result) return;
    const name = result.get("name");
    const planned = Number(result.get("plan"));
    const notes = result.get("notes");
    try {
      await apiPatch(`/api/admin/batches/${b.id}`, { name, planned_qty: planned, notes });
      showMessage("Замовлення оновлено", "ok");
      await loadBatches();
    } catch (e) {
      showMessage(e.message, "err");
    }
  }

  const createButton = find("new-batch-btn");
  if (actionHost) {
    createButton.style.removeProperty("margin-bottom");
    actionHost.append(createButton, closeButton);
  }
  createButton.addEventListener("click", () => {
    find("new-batch-form").hidden = false;
    populateModelSelect();
    find("nb-name").focus();
  });
  find("nb-cancel").addEventListener("click", () => {
    find("new-batch-form").hidden = true;
  });

  find("nb-create").addEventListener("click", async () => {
    const name = find("nb-name").value.trim();
    const id_product = parseInt(find("nb-model").value, 10);
    const planned_qty = parseInt(find("nb-plan").value, 10);
    const notes = find("nb-notes").value.trim() || null;
    if (!name) { showMessage("Введіть назву замовлення", "err"); return; }
    if (!id_product) { showMessage("Оберіть модель", "err"); return; }
    if (!Number.isFinite(planned_qty) || planned_qty < 0) { showMessage("План має бути ≥ 0", "err"); return; }
    try {
      await apiPost("/api/admin/batches", { name, id_product, planned_qty, notes });
      find("new-batch-form").hidden = true;
      find("nb-name").value = "";
      find("nb-plan").value = "";
      find("nb-notes").value = "";
      showMessage("Замовлення створено", "ok");
      await loadBatches();
    } catch (e) {
      showMessage(e.message, "err");
    }
  });

  closeButton.addEventListener("click", async () => {
    if (!await showDialog({ title: "Закрити поточне замовлення?", action: "Закрити замовлення", danger: true })) return;
    try {
      await apiPost("/api/admin/batches/close");
      showMessage("Замовлення закрито", "ok");
      await loadBatches();
    } catch (e) {
      showMessage(e.message, "err");
    }
  });

  await loadBatches();
  if (!getProducts) products = await apiGet("/api/admin/products");
}

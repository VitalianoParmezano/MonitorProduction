// Рендер картки світильника (формат розділу 7 README). Спільний для «Перевірки» й адмінки.
import { el } from "./ui.js?v=order-terms";

const DRIVER_CHARACTERISTIC = 1;

export function findCharacteristic(card, charId) {
  if (!card || !card.product) return null;
  for (const op of card.product.tech_process) {
    for (const ch of op.characteristics) {
      if (ch.id_characteristic === charId) return ch;
    }
  }
  for (const ch of card.extra_results || []) {
    if (ch.id_characteristic === charId) return ch;
  }
  return null;
}

export function findDriver(card) {
  const ch = findCharacteristic(card, DRIVER_CHARACTERISTIC);
  return ch && ch.value_text ? ch.value_text : null;
}

function verdictTag(ch) {
  if (ch.is_ok === true) return el("span", { class: "tag ok", text: "в нормі" });
  if (ch.is_ok === false) return el("span", { class: "tag bad", text: "поза нормою" });
  if (ch.value_number != null && ch.is_ok == null && ch.unit) {
    return el("span", { class: "tag muted", text: "норму не задано" });
  }
  return null;
}

function formatValue(ch) {
  if (ch.value_number != null) {
    return ch.unit ? `${ch.value_number} ${ch.unit}` : String(ch.value_number);
  }
  if (ch.value_text != null) {
    if (ch.photo_url) return ""; // фото виводиться окремо
    return ch.value_text;
  }
  return "—";
}

function normText(ch) {
  if (ch.min_value == null && ch.max_value == null) return "";
  const parts = [];
  if (ch.min_value != null) parts.push(`не менше ${ch.min_value}`);
  if (ch.max_value != null) parts.push(`не більше ${ch.max_value}`);
  return parts.join(", ");
}

export function renderCard(card, container, opts = {}) {
  container.textContent = "";

  const driver = findDriver(card);

  const header = el("div", { class: "card" }, [
    el("p", {}, [`ID: ${card.id} · Штрихкод: ${card.barcode}`]),
    el("p", {}, [
      `Драйвер: ${driver || "—"}`,
      ` · ${card.batch.name} (ID ${card.batch.id}) (${card.batch.status === "open" ? "відкрито" : "закрито"})`,
    ]),
    el("p", {}, [`Модель: ${card.product.name} · Створено: ${card.created_at ? new Date(card.created_at).toLocaleString("uk-UA") : "—"}`]),
  ]);
  container.appendChild(header);

  // Техпроцес
  const processCard = el("div", { class: "card" });
  processCard.appendChild(el("h3", { text: "Технологічний процес" }));
  const table = el("table");
  const tbody = el("tbody");

  for (const op of card.product.tech_process) {
    const testedTimes = op.characteristics.filter((c) => c.tested_at);
    const done = testedTimes.length > 0;
    const latest = testedTimes
      .map((c) => c.tested_at)
      .sort()
      .pop();

    const opRow = el("tr");
    const opTd = el("td", { colspan: "3" }, [
      el("strong", { text: `${op.position}. ${op.name}` }),
      el("span", { class: "hint", text: done ? ` · пройдено ${new Date(latest).toLocaleString("uk-UA")}` : " · ще не пройдено" }),
    ]);
    opRow.appendChild(opTd);
    tbody.appendChild(opRow);

    for (const ch of op.characteristics) {
      const tr = el("tr");
      tr.appendChild(el("td", { text: ch.name }));
      const valTd = el("td", { text: formatValue(ch) });
      const tag = verdictTag(ch);
      if (ch.photo_url) {
        valTd.textContent = "";
        valTd.appendChild(el("img", { class: "photo", src: ch.photo_url, alt: "Фото світильника" }));
      }
      if (tag) valTd.appendChild(el("span", { text: " " }));
      if (tag) valTd.appendChild(tag);
      tr.appendChild(valTd);
      tr.appendChild(el("td", { text: normText(ch) }));
      tbody.appendChild(tr);
    }
  }
  table.appendChild(tbody);
  processCard.appendChild(table);
  container.appendChild(processCard);

  // Додаткові / архівні результати
  if (card.extra_results && card.extra_results.length > 0) {
    const extra = el("div", { class: "card" });
    extra.appendChild(el("h3", { text: "Додаткові / архівні результати" }));
    for (const ch of card.extra_results) {
      const p = el("p", {}, [
        `${ch.operation_name} — ${ch.name}: ${formatValue(ch)} ${ch.unit || ""}`,
      ]);
      const tag = verdictTag(ch);
      if (tag) p.appendChild(el("span", { text: " " }));
      if (tag) p.appendChild(tag);
      if (ch.tested_at) p.appendChild(el("span", { class: "hint", text: ` (${new Date(ch.tested_at).toLocaleString("uk-UA")})` }));
      extra.appendChild(p);
    }
    container.appendChild(extra);
  }

  // Datasheet
  if (card.product.datasheet_url) {
    container.appendChild(
      el("p", {}, [el("a", { href: card.product.datasheet_url, target: "_blank", rel: "noopener", text: "Datasheet (PDF)" })])
    );
  }

  // Примітки
  const notesCard = el("div", { class: "card" });
  notesCard.appendChild(el("h3", { text: "Примітки" }));
  if (opts.editableNotes) {
    const textarea = el("textarea", { rows: "3", style: "resize:none" });
    textarea.value = card.notes || "";
    const hint = el("span", { class: "hint" });
    const saveBtn = el("button", { text: "Зберегти примітки" });
    saveBtn.addEventListener("click", async () => {
      saveBtn.disabled = true;
      try {
        await opts.onSaveNotes(textarea.value);
        hint.textContent = "Збережено";
      } catch (e) {
        hint.textContent = e.message;
      } finally {
        saveBtn.disabled = false;
      }
    });
    notesCard.append(textarea, el("div", { class: "row" }, [saveBtn, hint]));
  } else {
    notesCard.appendChild(el("p", { text: card.notes || "—" }));
  }
  container.appendChild(notesCard);
}

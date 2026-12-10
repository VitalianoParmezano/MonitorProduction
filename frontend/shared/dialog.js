import { el } from "./ui.js?v=order-terms";

export function showDialog({ title, fields = [], action, danger = false }) {
  const dialog = el("dialog", { class: "app-dialog", "aria-labelledby": "app-dialog-title" });
  const heading = el("h2", { id: "app-dialog-title", text: title });
  const form = el("form", { method: "dialog" });

  for (const [index, { name, label, value = "", ...attributes }] of fields.entries()) {
    const input = el("input", { name, ...attributes });
    input.value = value;
    if (index === 0) input.setAttribute("autofocus", "");
    const field = el("label", { text: label }, input);
    form.appendChild(field);
  }

  const cancel = el("button", { type: "button", text: "Скасувати" });
  if (!fields.length) cancel.setAttribute("autofocus", "");
  cancel.addEventListener("click", () => dialog.close());
  const submit = el("button", {
    type: "submit", value: "accept", class: danger ? "danger" : "primary", text: action,
  });
  form.appendChild(el("div", { class: "app-dialog-actions" }, [submit, cancel]));
  dialog.append(heading, form);
  document.body.appendChild(dialog);

  return new Promise((resolve) => {
    dialog.addEventListener("close", () => {
      const result = dialog.returnValue === "accept" ? new FormData(form) : null;
      dialog.remove();
      resolve(result);
    }, { once: true });
    dialog.showModal();
  });
}

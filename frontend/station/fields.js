// fields.js — будує поля введення за характеристиками техоперації.
// Вид введення визначає сама характеристика, а не код техоперації.

export const DRIVER_CHARACTERISTIC = 1;
export const PHOTO_CHARACTERISTIC = 4;

export function isNumeric(c) {
  return c.unit != null && c.unit !== "";
}

export function isPhoto(c) {
  return c.id === PHOTO_CHARACTERISTIC;
}

export function isDriver(c) {
  return c.id === DRIVER_CHARACTERISTIC;
}

// Створити поле введення числа або тексту (не фото).
export function makeValueField(c) {
  const wrap = document.createElement("label");
  const span = document.createElement("span");
  span.textContent = isNumeric(c) ? `${c.name} (${c.unit})` : c.name;
  const input = document.createElement("input");
  input.autocomplete = "off";
  input.dataset.characteristic = String(c.id);
  input.dataset.name = c.name;
  if (isNumeric(c)) {
    input.inputMode = "decimal";
    input.dataset.numeric = "1";
    input.placeholder = c.unit ? `значення, ${c.unit}` : "";
  } else {
    input.dataset.text = "1";
  }
  wrap.append(span, input);
  return { wrap, input };
}

// Створити блок норми для числової характеристики (показується після скану).
export function makeNormBox() {
  const div = document.createElement("div");
  div.className = "norm";
  div.hidden = true;
  return div;
}

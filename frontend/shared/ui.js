// Спільні дрібниці інтерфейсу: сповіщення, звук, блокування кнопок, DOM-помічник.

let toastTimer = null;

const orderMessages = new Map([
  ["Немає відкритої партії", "Немає відкритого замовлення"],
  ["Модель має партії; видалення неможливе", "У моделі є замовлення, тому її неможливо видалити"],
  ["Партію не знайдено", "Замовлення не знайдено"],
  ["Назва партії не може бути порожньою", "Назва замовлення не може бути порожньою"],
]);

function getToast() {
  let box = document.getElementById("message-toast");
  if (!box) {
    box = document.createElement("div");
    box.id = "message-toast";
    box.className = "toast";
    document.body.appendChild(box);
  }
  return box;
}

// Сповіщення не займає місця в потоці документа: це фіксований блок поверх сторінки,
// тому контент під ним не зміщується і не перегороджується.
export function showMessage(text, kind) {
  const box = getToast();
  box.textContent = orderMessages.get(text) ?? text;
  box.className = "toast " + (kind === "err" ? "err" : "ok");
  void box.offsetWidth; // перезапустити CSS-перехід при повторному показі
  box.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => box.classList.remove("show"), 4000);
}

export function hideMessage() {
  const box = document.getElementById("message-toast");
  if (!box) return;
  box.classList.remove("show");
  box.textContent = "";
  clearTimeout(toastTimer);
}

let audioCtx = null;

export function unlockSound() {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
  } catch {
    /* станція працює і без звуку */
  }
}

function beep(freq, duration) {
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    const osc = audioCtx.createOscillator();
    const gain = audioCtx.createGain();
    osc.type = "square";
    osc.frequency.value = freq;
    gain.gain.value = 0.06;
    osc.connect(gain);
    gain.connect(audioCtx.destination);
    osc.start();
    osc.stop(audioCtx.currentTime + duration);
  } catch {
    /* без звуку — не критично */
  }
}

export function playSound(kind) {
  if (kind === "ok") {
    beep(880, 0.12);
    setTimeout(() => beep(1320, 0.18), 120);
  } else {
    beep(220, 0.35);
  }
}

export function setBusy(btn, busy) {
  if (btn) btn.disabled = busy;
}

export function formatDateTime(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return d.toLocaleString("uk-UA");
}

// Десяткову кому («0,5») сприймати як крапку.
export function commaToDot(s) {
  return s.replace(",", ".");
}

// Допоміжник створення DOM-елемента (для картки світильника тощо).
export function el(tag, attrs = {}, children = []) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "text") node.textContent = v;
    else if (k === "class") node.className = v;
    else if (k === "html") node.innerHTML = v; // лише для статичної розмітки
    else node.setAttribute(k, v);
  }
  if (!Array.isArray(children)) children = [children];
  for (const c of children) {
    if (c == null) continue;
    node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
  }
  return node;
}

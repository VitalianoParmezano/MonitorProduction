// Екран техоперації: поля за характеристиками, скан штрихкоду, запис результату.
import { apiGet, apiPost, apiPostForm } from "/shared/api.js";
import { isNumeric, isPhoto, makeValueField, makeNormBox } from "./fields.js";
import { showMessage, hideMessage, playSound, setBusy, commaToDot } from "/shared/ui.js";
import { bindEnter, focusAndSelect } from "/shared/scanner.js";

const params = new URLSearchParams(location.search);
const opId = parseInt(params.get("op"), 10);
if (!opId) {
  document.body.textContent = "Техоперацію не знайдено";
  throw new Error("невідома техоперація");
}

const barcodeInput = document.getElementById("barcode");
const enterBtn = document.getElementById("enter-btn");
const submitBtn = document.getElementById("submit-btn");
const fieldsBox = document.getElementById("fields");

let info = null;
let card = null;
let fieldInputs = [];
let photoState = null;

setInterval(() => {
  document.getElementById("clock").textContent = new Date().toLocaleTimeString("uk-UA");
}, 1000);

function renderBatch() {
  const box = document.getElementById("batch-info");
  const b = info && info.batch;
  if (!b) {
    box.textContent = "Партію не відкрито";
  } else {
    box.textContent = `Партія №${b.id} — ${b.name}: готово ${b.done} / в процесі ${b.started} / план ${b.planned_qty}`;
  }
}

function buildFields() {
  fieldsBox.textContent = "";
  const chars = info.characteristics;
  const photoChars = chars.filter(isPhoto);
  const valueChars = chars.filter((c) => !isPhoto(c));

  if (photoChars.length > 0) {
    buildPhotoPanel(photoChars[0]);
    return;
  }

  fieldInputs = valueChars.map((c) => {
    const { wrap, input } = makeValueField(c);
    const normBox = makeNormBox();
    wrap.appendChild(normBox);
    fieldsBox.appendChild(wrap);
    return { c, input, normBox };
  });
}

async function lookupBarcode() {
  const barcode = barcodeInput.value.trim();
  if (!barcode) {
    showMessage("Відскануйте штрихкод світильника", "err");
    focusAndSelect(barcodeInput);
    return;
  }
  setBusy(enterBtn, true);
  try {
    card = await apiGet(`/api/units/${encodeURIComponent(barcode)}`);
    hideMessage();
    applyCard(card);
    focusValueField();
  } catch (e) {
    if (e.status === 404) {
      if (info.is_first_for_open_batch) {
        card = null;
        clearNorms();
        showMessage("Новий світильник буде створено", "ok");
        focusValueField();
      } else {
        card = null;
        showMessage("Штрихкод не знайдено", "err");
        playSound("err");
      }
    } else {
      showMessage(e.message, "err");
    }
  } finally {
    setBusy(enterBtn, false);
  }
}

function applyCard(c) {
  for (const f of fieldInputs) {
    if (!isNumeric(f.c)) continue;
    const ch = findCharacteristicInCard(c, f.c.id);
    if (ch && (ch.min_value != null || ch.max_value != null)) {
      const parts = [];
      if (ch.min_value != null) parts.push(`не менше ${ch.min_value} ${f.c.unit}`);
      if (ch.max_value != null) parts.push(`не більше ${ch.max_value} ${f.c.unit}`);
      f.normBox.textContent = parts.join(", ");
      f.normBox.hidden = false;
    } else {
      f.normBox.hidden = true;
    }
  }
  if (photoState) renderElectrical(c);
}

function clearNorms() {
  for (const f of fieldInputs) f.normBox.hidden = true;
}

function findCharacteristicInCard(c, charId) {
  if (!c || !c.product) return null;
  for (const op of c.product.tech_process) {
    for (const ch of op.characteristics) {
      if (ch.id_characteristic === charId) return ch;
    }
  }
  return null;
}

function focusValueField() {
  if (photoState) {
    focusAndSelect(barcodeInput);
    return;
  }
  const first = fieldInputs[0];
  if (first) focusAndSelect(first.input);
}

function collectValues() {
  const values = [];
  for (const f of fieldInputs) {
    const raw = f.input.value.trim();
    if (raw === "") continue;
    if (isNumeric(f.c)) {
      const v = parseFloat(commaToDot(raw));
      if (!Number.isFinite(v) || v < 0) {
        showMessage(`«${f.c.name}»: значення має бути числом ≥ 0`, "err");
        return null;
      }
      values.push({ id_characteristic: f.c.id, value_number: v });
    } else {
      values.push({ id_characteristic: f.c.id, value_text: raw });
    }
  }
  if (values.length === 0) {
    showMessage("Введіть значення", "err");
    return null;
  }
  return values;
}

function verdictFromCard(c) {
  if (!c || !c.product) return "ok";
  for (const op of c.product.tech_process) {
    if (op.id_tech_operation !== opId) continue;
    for (const ch of op.characteristics) {
      if (ch.is_ok === false) return "err";
    }
  }
  return "ok";
}

async function submit() {
  const barcode = barcodeInput.value.trim();
  if (!barcode) {
    showMessage("Відскануйте штрихкод світильника", "err");
    focusAndSelect(barcodeInput);
    return;
  }
  if (photoState) {
    submitPhoto(barcode);
    return;
  }
  const values = collectValues();
  if (values === null) return;

  setBusy(submitBtn, true);
  try {
    const c = await apiPost("/api/results", { barcode, id_tech_operation: opId, values });
    const kind = verdictFromCard(c);
    showMessage(kind === "ok" ? "Збережено" : "Поза нормою", kind);
    playSound(kind);
    resetAfterSubmit();
    refreshBatch();
  } catch (e) {
    showMessage(e.message, "err");
    playSound("err");
  } finally {
    setBusy(submitBtn, false);
  }
}

function resetAfterSubmit() {
  barcodeInput.value = "";
  card = null;
  for (const f of fieldInputs) {
    f.input.value = "";
    f.normBox.hidden = true;
  }
  focusAndSelect(barcodeInput);
}

async function refreshBatch() {
  try {
    const op = await apiGet(`/api/tech-operations/${opId}`);
    info.batch = op.batch;
    renderBatch();
  } catch {
    /* тимчасова помилка мережі */
  }
}

// --- Фото-панель ---

function buildPhotoPanel(photoChar) {
  const box = document.createElement("div");

  const video = document.createElement("video");
  video.autoplay = true;
  video.playsInline = true;
  video.muted = true;

  const canvas = document.createElement("canvas");
  canvas.hidden = true;

  const selectLabel = document.createElement("label");
  selectLabel.textContent = "Камера";
  const select = document.createElement("select");
  selectLabel.appendChild(select);

  const elec = document.createElement("div");
  elec.className = "hint";
  elec.id = "elec-params";
  elec.textContent = "Електричні параметри: Z2M ще не підключено";

  box.append(video, canvas, selectLabel, elec);
  fieldsBox.appendChild(box);

  submitBtn.textContent = "Зафіксувати";

  let stream = null;
  let currentDeviceId = localStorage.getItem("cameraDeviceId") || null;

  photoState = { photoChar, video, canvas, select, elec, stream, currentDeviceId };

  async function listCameras() {
    try {
      const devices = await navigator.mediaDevices.enumerateDevices();
      const cams = devices.filter((d) => d.kind === "videoinput");
      select.textContent = "";
      cams.forEach((c, i) => {
        const opt = document.createElement("option");
        opt.value = c.deviceId;
        opt.textContent = c.label || `Камера ${i + 1}`;
        select.appendChild(opt);
      });
      if (cams.length === 0) return;
      if (photoState.currentDeviceId && cams.some((c) => c.deviceId === photoState.currentDeviceId)) {
        select.value = photoState.currentDeviceId;
      } else {
        photoState.currentDeviceId = cams[0].deviceId;
        select.value = photoState.currentDeviceId;
      }
    } catch {
      /* без списку камер */
    }
  }

  async function startCamera() {
    await listCameras();
    try {
      const constraints = photoState.currentDeviceId
        ? { video: { deviceId: { exact: photoState.currentDeviceId } } }
        : { video: true };
      photoState.stream = await navigator.mediaDevices.getUserMedia(constraints);
      video.srcObject = photoState.stream;
    } catch {
      showMessage("Немає доступу до камери (потрібен HTTPS)", "err");
    }
  }

  function stopCamera() {
    if (photoState.stream) {
      photoState.stream.getTracks().forEach((t) => t.stop());
      photoState.stream = null;
    }
  }

  select.addEventListener("change", async () => {
    photoState.currentDeviceId = select.value;
    localStorage.setItem("cameraDeviceId", photoState.currentDeviceId);
    stopCamera();
    await startCamera();
  });

  window.addEventListener("beforeunload", stopCamera);
  startCamera();
}

function renderElectrical(c) {
  const box = document.getElementById("elec-params");
  if (!box) return;
  const numeric = info.characteristics.filter(isNumeric);
  const parts = [];
  for (const ch of numeric) {
    const found = findCharacteristicInCard(c, ch.id);
    if (found && found.value_number != null) {
      const status = found.is_ok === false ? "поза нормою"
        : found.is_ok === true ? "в нормі" : "норму не задано";
      parts.push(`${found.name}: ${found.value_number} ${found.unit || ""} (${status})`.trim());
    }
  }
  box.textContent = parts.length
    ? parts.join(" · ")
    : "Електричні параметри: Z2M ще не підключено";
}

function submitPhoto(barcode) {
  const st = photoState;
  if (!st) return;
  const canvas = st.canvas;
  const video = st.video;
  canvas.width = video.videoWidth;
  canvas.height = video.videoHeight;
  canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
  canvas.toBlob(async (blob) => {
    if (!blob) {
      showMessage("Не вдалося зняти кадр", "err");
      return;
    }
    const fd = new FormData();
    fd.append("barcode", barcode);
    fd.append("id_characteristic", String(st.photoChar.id));
    fd.append("photo", blob, "photo.jpg");
    setBusy(submitBtn, true);
    try {
      const c = await apiPostForm("/api/results/photo", fd);
      showMessage("Зафіксовано", "ok");
      playSound("ok");
      card = c;
      renderElectrical(c);
      barcodeInput.value = "";
      focusAndSelect(barcodeInput);
      refreshBatch();
    } catch (e) {
      showMessage(e.message, "err");
      playSound("err");
    } finally {
      setBusy(submitBtn, false);
    }
  }, "image/jpeg", 0.9);
}

enterBtn.addEventListener("click", lookupBarcode);
submitBtn.addEventListener("click", submit);
bindEnter(barcodeInput, lookupBarcode);

// --- Ініціалізація ---

(async () => {
  try {
    info = await apiGet(`/api/tech-operations/${opId}`);
    document.getElementById("op-name").textContent = info.name;
    document.getElementById("station-title").textContent = info.name;
    buildFields();
    renderBatch();
    focusAndSelect(barcodeInput);
  } catch (e) {
    document.body.textContent = e.status === 404 ? "Техоперацію не знайдено" : e.message;
  }
})();

setInterval(refreshBatch, 7000);



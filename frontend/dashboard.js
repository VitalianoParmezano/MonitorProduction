import { apiGet } from "/shared/api.js";
import { focusAndSelect } from "/shared/scanner.js";

const form = document.getElementById("station-form");
const input = document.getElementById("ws");
const openButton = document.getElementById("open-btn");
const stationStatus = document.getElementById("station-status");
const stationError = document.getElementById("station-error");
const batchStatus = document.getElementById("batch-status");
const batchDetails = document.getElementById("batch-details");
const batchPlaceholder = document.getElementById("batch-placeholder");
const today = document.getElementById("today");
const date = new Date();
const timeZone = "Europe/Kyiv";
today.dateTime = new Intl.DateTimeFormat("sv-SE", { timeZone }).format(date);
today.textContent = new Intl.DateTimeFormat("uk-UA", {
  timeZone, weekday: "long", day: "numeric", month: "long",
}).format(date);

const numberFormat = new Intl.NumberFormat("uk-UA");
let activeBatch = false;
let loading = false;
let opening = false;

async function loadBatch() {
  if (loading) return;
  loading = true;
  let batch;
  let unavailable = false;
  try {
    batch = await apiGet("/api/batches/current");
  } catch {
    unavailable = true;
  } finally {
    loading = false;
  }

  const shouldFocus = Boolean(batch) && input.disabled && document.activeElement === document.body;
  activeBatch = Boolean(batch);
  input.disabled = !activeBatch;
  openButton.disabled = !activeBatch || opening;
  batchStatus.dataset.active = String(activeBatch);
  batchStatus.textContent = unavailable ? "Немає зв’язку" : batch ? "Відкрито" : "Закрито";
  batchDetails.hidden = !activeBatch;
  batchPlaceholder.hidden = activeBatch;
  batchPlaceholder.textContent = unavailable
    ? "Не вдалося отримати дані. Спробуємо знову автоматично."
    : "Наразі немає відкритого замовлення.";
  stationStatus.hidden = activeBatch;
  stationStatus.textContent = unavailable
    ? "Очікуємо з’єднання з сервером."
    : "Робоча станція доступна після відкриття замовлення.";

  if (batch) {
    document.getElementById("batch-name").textContent = `${batch.name} (ID ${batch.id})`;
    document.getElementById("batch-model").textContent = batch.product.name;
    document.getElementById("batch-plan").textContent = numberFormat.format(batch.planned_qty);
    document.getElementById("batch-done").textContent = numberFormat.format(batch.done);
    document.getElementById("batch-defects").textContent = numberFormat.format(batch.with_defect);
  }
  if (shouldFocus) focusAndSelect(input);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (opening || !activeBatch) return;
  const number = input.valueAsNumber;
  if (!Number.isSafeInteger(number) || number < 1) {
    stationError.hidden = false;
    stationError.textContent = "Введіть коректний номер робочої станції.";
    focusAndSelect(input);
    return;
  }

  opening = true;
  openButton.disabled = true;
  stationError.hidden = true;
  try {
    const station = await apiGet(`/api/workstations/${number}`);
    location.href = `/station/?op=${station.id_tech_operation}&ws=${number}`;
  } catch (error) {
    stationError.hidden = false;
    stationError.textContent = error.status === 404 ? "Робочу станцію не знайдено" : error.message;
    opening = false;
    openButton.disabled = !activeBatch;
    if (activeBatch) focusAndSelect(input);
  }
});

input.addEventListener("input", () => { stationError.hidden = true; });

loadBatch();
setInterval(loadBatch, 10000);

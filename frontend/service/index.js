// Вікно «Перевірка»: картка світильника за штрихкодом, редагування лише приміток.
import { apiGet, apiPatch } from "/shared/api.js";
import { renderCard } from "/shared/card.js?v=order-id";
import { showMessage, hideMessage, setBusy } from "/shared/ui.js?v=order-terms";
import { bindEnter, focusAndSelect } from "/shared/scanner.js";

const barcodeInput = document.getElementById("barcode");
const findBtn = document.getElementById("find-btn");
const cardBox = document.getElementById("card");

async function find() {
  const barcode = barcodeInput.value.trim();
  if (!barcode) {
    showMessage("Відскануйте штрихкод світильника", "err");
    focusAndSelect(barcodeInput);
    return;
  }
  setBusy(findBtn, true);
  try {
    const card = await apiGet(`/api/units/${encodeURIComponent(barcode)}`);
    renderCard(card, cardBox, {
      editableNotes: true,
      onSaveNotes: async (notes) => {
        await apiPatch(`/api/units/${encodeURIComponent(card.barcode)}`, { notes });
      },
    });
    hideMessage();
  } catch (e) {
    cardBox.textContent = "";
    showMessage(e.message, "err");
  } finally {
    setBusy(findBtn, false);
  }
}

findBtn.addEventListener("click", find);
bindEnter(barcodeInput, find);
focusAndSelect(barcodeInput);

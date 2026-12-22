import { mountOrders } from "/shared/orders.js?v=defect-events";
import { showMessage } from "/shared/ui.js?v=order-terms";

async function init() {
  try {
    await mountOrders(document.getElementById("panel-batches"), {
      actionHost: document.getElementById("orders-header"),
    });
  } catch (e) {
    if (e.status === 401) {
      showMessage("Потрібна авторизація. Оновіть сторінку та введіть логін і пароль.", "err");
    } else {
      showMessage(e.message, "err");
    }
  }
}

init();

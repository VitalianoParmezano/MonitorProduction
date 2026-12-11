export function bindFullscreen(button, reportError) {
  if (!document.fullscreenEnabled) return;

  function update() {
    const pageFullscreen = Boolean(document.fullscreenElement);
    const browserFullscreen = window.fullScreen === true;
    const active = pageFullscreen || browserFullscreen;
    const label = browserFullscreen && !pageFullscreen
      ? "Вийти з повноекранного режиму браузера: F11"
      : active ? "Вийти з повного екрана" : "На весь екран";
    button.dataset.fullscreen = active ? "active" : "inactive";
    button.title = label;
    button.setAttribute("aria-label", label);
  }

  document.addEventListener("fullscreenchange", update);
  window.addEventListener("resize", update);
  button.addEventListener("click", async () => {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else if (window.fullScreen === true) {
        reportError("Натисніть F11, щоб вийти з повноекранного режиму браузера", "err");
      } else {
        await document.documentElement.requestFullscreen();
      }
    } catch {
      reportError("Не вдалося змінити повноекранний режим", "err");
    }
  });
  update();
  button.hidden = false;
}

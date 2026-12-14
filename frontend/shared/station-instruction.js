import { el } from "./ui.js?v=order-terms";

export function mountStationInstruction(container) {
  const toggle = el("button", {
    type: "button",
    class: "station-instruction-toggle",
    "aria-expanded": "false",
    "aria-controls": "station-instruction",
    text: "Інструкція",
  });
  const heading = el("h2", { id: "station-instruction-title", text: "Інструкція" });
  const link = el("a", { target: "_blank", rel: "noopener", text: "Відкрити PDF в окремій вкладці" });
  const frame = el("iframe", { title: "PDF-інструкція до техоперації" });
  const preview = el("div", { class: "station-instruction-preview", hidden: "" }, [frame, link]);
  const unavailable = el("p", { class: "hint", text: "Інструкція недоступна." });
  const panel = el("section", {
    id: "station-instruction",
    class: "card station-instruction",
    "aria-labelledby": "station-instruction-title",
    hidden: "",
  }, [heading, unavailable, preview]);
  document.getElementById("fullscreen-toggle").after(toggle);
  container.appendChild(panel);

  let currentUrl = null;
  function loadPreview() {
    if (panel.hidden || !currentUrl || frame.hasAttribute("src")) return;
    frame.src = `/vendor/pdfjs-6.5.438/web/viewer.html?file=${encodeURIComponent(currentUrl)}#zoom=page-width`;
  }

  toggle.addEventListener("click", () => {
    panel.hidden = !panel.hidden;
    toggle.setAttribute("aria-expanded", String(!panel.hidden));
    loadPreview();
  });

  return (url) => {
    const nextUrl = typeof url === "string" && url.startsWith("/uploads/instructions/") ? url : null;
    if (currentUrl === nextUrl) return;
    currentUrl = nextUrl;
    frame.removeAttribute("src");
    preview.hidden = !currentUrl;
    unavailable.hidden = Boolean(currentUrl);
    if (currentUrl) {
      link.href = currentUrl;
      loadPreview();
    } else {
      link.removeAttribute("href");
    }
  };
}

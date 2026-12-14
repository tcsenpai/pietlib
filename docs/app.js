/* Progressive enhancement for the pietlib showroom:
 * 1. Copy install snippet
 * 2. Filter release dispatches
 * 3. Pixel-exact codel zoom inspector for executable Piet PNGs
 */
(function () {
  "use strict";

  // 1. Copy install command
  const copyBtn = document.getElementById("copy-install");
  const installCmd = document.getElementById("install-cmd");
  if (copyBtn && installCmd && navigator.clipboard) {
    copyBtn.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(installCmd.textContent.trim());
        const prev = copyBtn.textContent;
        copyBtn.textContent = "Copied";
        setTimeout(() => {
          copyBtn.textContent = prev;
        }, 1600);
      } catch (_) {
        // Clipboard permission denied; leave selectable text as fallback
      }
    });
  }

  // 2. Filter dispatches
  const filterBtns = Array.from(document.querySelectorAll(".filter-btn"));
  const dispatches = Array.from(document.querySelectorAll(".dispatch"));
  filterBtns.forEach((btn) => {
    btn.addEventListener("click", () => {
      const kind = btn.dataset.filter;
      filterBtns.forEach((b) => b.setAttribute("aria-pressed", String(b === btn)));
      dispatches.forEach((el) => {
        el.hidden = kind !== "all" && el.dataset.kind !== kind;
      });
    });
  });

  // 3. Pixelated codel inspector dialog
  const dialog = document.getElementById("inspector");
  const imgEl = document.getElementById("inspector-img");
  const titleEl = document.getElementById("inspector-title");
  const closeBtn = document.getElementById("inspector-close");
  const zoomBtns = Array.from(document.querySelectorAll("[data-zoom]"));

  function applyZoom(mode) {
    zoomBtns.forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.zoom === mode)));
    if (mode === "fit") {
      imgEl.style.width = "100%";
      imgEl.style.height = "auto";
    } else {
      const scale = Number(mode) || 1;
      const nw = imgEl.naturalWidth || 600;
      imgEl.style.width = `${nw * scale}px`;
      imgEl.style.height = "auto";
    }
  }

  if (dialog && imgEl && titleEl) {
    document.querySelectorAll("[data-inspect]").forEach((trigger) => {
      trigger.addEventListener("click", () => {
        imgEl.src = trigger.dataset.inspect;
        imgEl.alt = trigger.dataset.title || "Executable Piet painting";
        titleEl.textContent = trigger.dataset.title || "Specimen";
        applyZoom("fit");
        dialog.showModal();
      });
    });

    zoomBtns.forEach((btn) => {
      btn.addEventListener("click", () => applyZoom(btn.dataset.zoom));
    });

    if (closeBtn) {
      closeBtn.addEventListener("click", () => dialog.close());
    }
    dialog.addEventListener("click", (e) => {
      if (e.target === dialog) dialog.close();
    });
  }
})();

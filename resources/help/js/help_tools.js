"use strict";

// No fetch, CDN, storage or network request: file:// works offline.
document.querySelectorAll("[data-copy]").forEach(button => {
  button.addEventListener("click", async () => {
    const source = document.getElementById(button.dataset.copy);
    const text = source.value === undefined ? source.textContent : source.value;
    const status = document.getElementById("copy-status");
    try {
      if (!navigator.clipboard) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(text);
      status.textContent = "コピーしました。";
    } catch {
      const fallback = document.createElement("textarea");
      fallback.value = text;
      fallback.setAttribute("aria-label", "コピーするコード");
      button.after(fallback);
      fallback.focus();
      fallback.select();
      status.textContent = "自動コピーできません。選択されたコードをCtrl+Cでコピーしてください。";
    }
  });
});

const tool = document.querySelector("[data-tool]");
if (tool) {
  const preview = document.getElementById("tool-preview");
  const output = document.getElementById("tool-code");
  const value = id => document.getElementById(id).value;
  const update = () => {
    let css = "";
    switch (tool.dataset.tool) {
      case "spacing":
        css = `margin: ${value("margin")}px; padding: ${value("padding")}px;`;
        break;
      case "font":
        css = `font-size: ${value("size")}${value("unit")};`;
        document.getElementById("font-parent").style.fontSize = `${value("parent")}px`;
        break;
      case "colors":
        css = `color: ${value("foreground")}; background-color: ${value("background")}; border: ${value("border-width")}px solid ${value("border-color")}; padding: 16px;`;
        break;
      case "table":
        css = `width: ${value("width")}px; table-layout: ${value("layout")}; overflow-wrap: anywhere;`;
        break;
    }
    preview.style.cssText = css;
    output.value = css;
    tool.querySelectorAll("input[type=range]").forEach(input => {
      document.getElementById(`${input.id}-value`).textContent = input.value;
    });
    if (tool.dataset.tool === "font") {
      document.getElementById("computed-size").textContent = getComputedStyle(preview).fontSize;
    }
  };
  tool.addEventListener("input", update);
  tool.addEventListener("change", update);
  tool.addEventListener("reset", () => {
    // reset event precedes the browser's default resetting of input values.
    queueMicrotask(update);
  });
  update();
}

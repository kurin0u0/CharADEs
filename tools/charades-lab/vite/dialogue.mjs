// This function runs on the isolated preview origin. It has no controller credentials.
function install(origin) {
  function hover() {
    // In quirks mode a bare :hover only matches links, even over a visible button.
    const leaf = [...document.querySelectorAll(":is(*):hover")].at(-1);
    const el = leaf?.closest("button,a[href],h1,h2,h3,h4,h5,h6,input,textarea,select");
    if (!el || leaf.closest("[contenteditable],[inert],[aria-hidden=true]") ||
        el.matches(":disabled") || el.type === "password" ||
        el.querySelector("input,select,textarea,[contenteditable]") ||
        !el.checkVisibility({opacityProperty:true, visibilityProperty:true})) return null;
    const box = el.getBoundingClientRect();
    if (!el.contains(document.elementFromPoint(box.x + box.width/2, box.y + box.height/2))) return null;
    const kind = el.matches("button") ? "button" : el.matches("a") ? "link" :
      el.matches("input,textarea,select") ? "field" : "heading";
    // A field can only contribute its declared label, never its text, value or selected option.
    const text = kind === "field" || el.childElementCount ? "" : el.innerText;
    const label = (el.getAttribute("aria-label") || text).trim();
    if (label.length > 48 || !/^[\p{L}\p{N}_ +./-]+$/u.test(label)) return null;
    return {kind, label};
  }

  addEventListener("message", event => {
    if (window === parent || event.source !== parent || event.origin !== origin ||
        event.data !== "charades:focus" || event.ports.length !== 1) return;
    const [port] = event.ports;
    try {
      port.postMessage(hover());
    } finally { port.close(); }
  });
}

export function dialogueBridge(origin, nonce) {
  return {
    name: "charades-dialogue",
    transformIndexHtml() {
      return [{tag: "script", attrs: {nonce}, children: "(" + install.toString() + ")(" +
        JSON.stringify(origin) + ");", injectTo: "head"}];
    }
  };
}

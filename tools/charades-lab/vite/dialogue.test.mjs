// Synthetic, cross-origin frames. No screen or microphone permissions.
import {strict as assert} from "node:assert";
import test from "node:test";
import {chromium} from "playwright-core";
import {dialogueBridge} from "./dialogue.mjs";

test("preview sends only visible control labels to the requesting controller port", async () => {
  const origin = "http://127.0.0.1:47120", preview = "http://127.0.0.1:47121";
  const [{attrs, children}] = dialogueBridge(origin, "test").transformIndexHtml();
  assert.equal(attrs.nonce, "test");
  const browser = await chromium.launch({channel:"chrome", headless:true});
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(4000);
    await page.route("**/*", route => {
      const url = new URL(route.request().url());
      if (url.origin === origin) return route.fulfill({contentType:"text/html",
        body:'<iframe width="900" height="600" src="' + preview + '/"></iframe>'});
      if (url.origin !== preview) return route.abort();
      return route.fulfill({contentType:"text/html", body:`<!doctype html>
        <script>${children}</script>
        <style>button,a,input {display:block;margin:10px}</style>
        <button id="ok">Save</button><a href="/">Home</a><h2>Title</h2>
        <input id="name" aria-label="Name" value="private">
        <input id="secret" aria-label="Password" type="password" value="private">
        <input id="unlabelled" value="private">
        <div contenteditable><button id="editable">private</button></div>
        <button id="hidden" style="opacity:0">private</button>
        <button id="long">${"a".repeat(49)}</button>`});
    });
    await page.goto(origin);
    const iframe = page.frame({url:preview + "/"});
    async function request(selector, message = "charades:focus") {
      await iframe.locator(selector).hover({force:true});
      return page.evaluate(({preview, message}) => new Promise(resolve => {
        const {port1, port2} = new MessageChannel();
        port1.onmessage = e => { port1.close(); resolve(e.data); };
        frames[0].postMessage(message, preview, [port2]);
        setTimeout(() => { port1.close(); resolve("timeout"); }, 300);
      }), {preview, message});
    }
    assert.deepEqual(await request("#ok"), {kind:"button", label:"Save"});
    assert.deepEqual(await request("a"), {kind:"link", label:"Home"});
    assert.deepEqual(await request("h2"), {kind:"heading", label:"Title"});
    assert.deepEqual(await request("#name"), {kind:"field", label:"Name"});
    for (const selector of ["#secret","#unlabelled","#editable","#hidden","#long"]) {
      assert.equal(await request(selector), null, selector);
    }
    assert.equal(await request("#ok", "other"), "timeout");
    assert.equal(await iframe.evaluate(async origin => {
      const calls = [];
      for (const [source, sender] of [[window,origin], [parent,"https://example.invalid"]]) {
        const {port1, port2} = new MessageChannel();
        port1.onmessage = () => calls.push("replied");
        dispatchEvent(new MessageEvent("message", {data:"charades:focus", ports:[port2], source, origin:sender}));
      }
      await new Promise(resolve => setTimeout(resolve, 60));
      return calls.length;
    }, origin), 0);
  } finally { await browser.close(); }
});

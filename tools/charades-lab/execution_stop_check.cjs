// E9. Serve the real project page from disk. Intercept every request, including both preview URLs.
"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const {chromium} = require("playwright-core");

const url = "http://127.0.0.1:41111/";
const old = "http://127.0.0.1:41112/" + "a".repeat(32) + "/";
const other = old.replace("41112", "41113");
const id = "b".repeat(24);
const task = {branch:"feat/voice-" + id + "-astra", worktree:"/fixture/tasks/" + id};
const R = 20;
const stop = "正在停止，等待确认进程退出。";
const cancelled = "任务已停止。";
const candidate = "候选尚未写入或运行，请核对本轮差异和完整 API。";
const draft = {stage:"SPEC_DRAFTING", elapsed_ms:3, tokens:null};
const coding = {stage:"EXECUTING", elapsed_ms:12, tokens:null};
function events(s, ...messages) {
  return [...s.events, ...messages.map((message, i) => ({message, ms:30 + s.events.length + i}))];
}
function withActions(s, ...actions) {
  return {...s, actions, can_discard:actions.includes("discard")};
}
function executing(iteration, joint = false) {
  const selected = joint ? ["src/App.jsx", "api/index.mjs"] : ["src/App.jsx"];
  const spec = {goal:"标题", scope:selected.join("\n"), behavior:"改标题", non_goals:"保留",
    acceptance:"可见", question:""};
  return withActions({...task, repo:"/fixture/project", base:"a".repeat(40),
    ...(joint ? {stack:true, api_entry:selected[1], worktree:task.worktree+"/repo"} : {}),
    phase:"EXECUTING", iteration, revision:R, file:selected[0], selected, files:selected, spec,
    realtime:"local", voice_scope:"c".repeat(24), milestone:"coding", vite:".",
    dev_url:iteration ? old : "", dev_pending:false, preview:"", diff:iteration ? "+ old" : "",
    transcript:"", error:"", commit:"", elapsed_ms:10, decoding:false,
    events:events({events:[]}, "请核对 Spec。", iteration ? "已批准，正在核对工作区。" :
      "已批准，正在创建独立工作区。", "工作区已核对，正在生成修改。"), usage:[draft]}, "stop");
}
function stopping(s) {
  return withActions({...s, phase:"STOPPING", milestone:"stopping", revision:R+1, events:events(s, stop)});
}
function finish(s, phase, milestone, message, ...actions) {
  return withActions({...s, phase, milestone, revision:s.revision+1, elapsed_ms:coding.elapsed_ms,
    events:events(s, message), usage:[...s.usage,coding], error:phase === "FAILED" ? message : ""}, ...actions);
}
function cancel(s, ...actions) {
  return finish(stopping(s), "CANCELLED", "cancelled", cancelled, ...actions);
}
function published(s) {
  const preview = finish(s, "PREVIEW_ALIGN", "ready", "第 " + (s.iteration+1) + " 版已准备好，请核对累计改动。",
    "listen", "commit", "note", ...(s.iteration ? ["undo"] : []), "discard");
  return {...preview, iteration:s.iteration+1, dev_url:old, diff:"+ new"};
}

async function check(page) {
  const errors = [], failures = [];
  let next, result, receipt, posts, reads, loads, cases = 0;
  page.setDefaultTimeout(5000);
  page.on("pageerror", () => errors.push("script"));
  // Hold only background polling. Release one actual scheduled read per step.
  await page.addInitScript(() => {
    const timer = window.setTimeout;
    window.setTimeout = (fn, ms, ...args) => {
      if (ms === 350 && fn.name === "refresh") {
        window.pendingRead = fn;
        return 0;
      }
      return timer(fn, ms, ...args);
    };
  });
  await page.route("**/*", route => {
    const req = route.request(), target = req.url();
    if (req.method() === "POST" && target === url+"action") {
      posts.push(req.postDataJSON());
      next = result;
      if (receipt === "lost") return route.abort();
      if (receipt === "conflict") return route.fulfill({status:409,json:{error:"conflict"}});
      return route.fulfill({json:receipt});
    }
    if (req.method() === "GET") {
      if (target === url+"state") {
        reads++;
        return next ? route.fulfill({json:next}) : route.abort();
      }
      if (target === old || target === other) {
        loads.push(target === old ? "old" : "other");
        return route.fulfill({contentType:"text/html",body:"fixture"});
      }
      if (target === url || (target.startsWith(url) && /^[a-z_]+\.(css|js)$/.test(target.slice(url.length)))) {
        return route.fulfill({path:path.join(__dirname, target.slice(url.length) || "project.html")});
      }
    }
    errors.push("unexpected request");
    return route.abort();
  });
  async function begin(start, after, response = "lost") {
    next = start;
    result = after;
    receipt = response;
    posts = []; reads = 0; loads = [];
    await page.goto(url);
    await page.locator("#stop:enabled").waitFor();
    // Await the real click handler, including its immediate recovery GET.
    await page.locator("#stop").evaluate(el => el.onclick());
  }
  async function poll(snapshot) {
    next = snapshot;
    await page.evaluate(() => {
      const read = window.pendingRead;
      window.pendingRead = null;
      return read();
    });
  }
  async function view() {
    return page.evaluate(() => {
      const el = id => document.getElementById(id);
      return {
        offline:!el("refresh").hidden, revision:el("revision").textContent, title:el("title").textContent,
        live:el("live")?.src || "", stop:!el("stop").hidden && !el("stop").disabled,
        actions:["resume","discard","reset","commit","run","reject","undo"].filter(id => !el(id).hidden)
      };
    });
  }
  async function verify(name, valid, expectedReads) {
    cases++;
    if (!valid || reads !== expectedReads || loads.includes("other")) failures.push(name);
    assert.deepEqual(posts,[{action:"stop",revision:R}]);
  }
  async function accepted(name, expected, count = 2) {
    const v = await view();
    const titles = {CANCELLED:"已停止执行。", FAILED:expected.actions.length ? "本轮未完成。" : "任务已冻结。",
      AWAITING_RUN:"检查候选代码。", PREVIEW_ALIGN:"看看改得对不对。"};
    const visible = expected.actions.filter(a => !["listen","note"].includes(a));
    await verify(name, !v.offline && !v.stop && v.revision === "rev "+expected.revision &&
      v.title === titles[expected.phase] && v.live === (expected.dev_url || "") &&
      v.actions.sort().join() === visible.sort().join(), count);
  }
  async function blocked(name, start, count = 2) {
    const v = await view();
    await verify(name, v.offline && !v.stop && !v.actions.length && v.revision === "rev "+start.revision &&
      !v.title.includes("已停止执行") && v.live === (start.dev_url || ""), count);
  }
  const first = executing(0), current = executing(2), joint = executing(2,true);
  const empty = {...first, branch:"", worktree:"", milestone:"preparing", events:first.events.slice(0,-1)};
  const discarded = cancel(first,"discard"), reset = cancel(empty,"reset");
  const resumed = cancel(current,"resume","discard");
  const waiting = {...finish(joint,"AWAITING_RUN","candidate",candidate,"run","reject"),
    candidate:{source:"fixture",diff:"+ candidate",api_changed:true}};
  const rejected = {...waiting,phase:"CANCELLED",milestone:"cancelled",revision:R+2,
    events:events(waiting,"已拒绝候选，本轮没有写入或运行。"),actions:["resume","discard"],can_discard:true};
  delete rejected.candidate;
  const failed = finish(current,"FAILED","failed","准备失败","resume","discard");
  const frozen = {...finish(stopping(current),"FAILED","failed","保留现场"),dev_url:""};
  const gone = withActions({...frozen,error:"服务已退出",events:events(stopping(current),"服务已退出")},"discard");
  const direct = published(current);
  for (const [name, start, bad] of [
    ["branch",first,{...discarded,branch:"another"}],
    ["events erased",first,{...discarded,events:[]}],
    ["usage prefix lost",first,{...discarded,usage:[coding]}],
    ["unexpected resume",first,withActions(discarded,"resume","discard")],
    ["unknown first binding",empty,discarded],
    ["partial first binding",empty,{...reset,branch:task.branch}],
    ["restarted history",current,{...resumed,events:events({events:[]},stop,cancelled)}],
    ["changed scope",current,{...resumed,voice_scope:"other"}],
    ["changed selection",current,{...resumed,selected:["unrelated"]}],
    ["changed worktree",current,{...resumed,worktree:"unrelated"}],
    ["duplicate usage",current,{...resumed,usage:[draft,coding,coding]}],
    ["wrong stage",current,{...resumed,usage:[draft,draft]}],
    ["reversed events",current,{...resumed,events:events(current,cancelled,stop)}],
    ["already finished at R",current,{...current,events:events(current,cancelled)}],
    ["candidate before Stop",joint,{...cancel(joint,"resume","discard"),events:events(joint,candidate,stop,cancelled)}],
    ["candidate rejected",joint,rejected],
    ["candidate commit",joint,withActions(waiting,"run","reject","commit")],
    ["missing API impact",joint,{...waiting,candidate:{source:"fixture",diff:"+ candidate"}}],
    ["joint direct",joint,published(joint)],
    ["wrong iteration",current,{...resumed,iteration:3}],
    ["wrong address",current,{...resumed,dev_url:other}],
    ["missing address",current,{...failed,dev_url:""}],
    ["stale preview",current,{...direct,iteration:2}],
    ["extra local action",current,withActions(direct,...direct.actions,"local_spec")],
    ["wrong preview address",current,{...direct,dev_url:other}],
    ["cancel at R+1",current,{...resumed,revision:R+1}],
    ["stale stop",current,{...resumed,revision:R-1}],
    ["old actions",current,withActions(resumed,"resume","discard","commit")],
    ["contradictory progress",current,{...resumed,milestone:"ready"}],
    ["unconfirmed exit",current,withActions(frozen,"resume","discard")],
  ]) {
    await begin(start,bad,cases < 4 || cases%2 === 0 ? "lost" : "conflict");
    await blocked(name,start);
  }
  for (const [name, start, good] of [
    ["skip STOPPING",first,discarded], ["no task",empty,reset],
    ["return to V",current,resumed], ["failure",current,failed],
    ["first preview",first,published(first)], ["direct preview",current,direct],
    ["joint candidate",joint,waiting], ["frozen",current,frozen], ["lost service",current,gone],
  ]) {
    await begin(start,good,good.revision === R+1 ? "conflict" : "lost");
    await accepted(name,good);
  }
  for (const [name,bad] of [["regression",current],["same R+1",direct],
      ["changed in flight",{...resumed,worktree:"another"}],["changed prefix",{...resumed,
        events:events(current,"正在编译并核对 React 模块。",stop,cancelled)}]]) {
    const acceptedStop = stopping(current);
    await begin(current,acceptedStop);
    await poll(bad);
    await blocked(name,acceptedStop,3);
  }
  await begin(current,null);
  await blocked("first GET failed",current);
  next = current;
  await page.locator("#refresh").click();
  await page.locator("#refresh").waitFor({state:"hidden"});
  const recovered = await view();
  await verify("manual R is read only",!recovered.stop && !recovered.actions.length &&
    recovered.revision === "rev "+R && recovered.live === old,3);
  await poll(stopping(current));
  await poll(resumed);
  await accepted("manual GET",resumed,5);
  await begin(current,{...stopping(current),dev_pending:true,dev_url:""});
  await poll(gone);
  await accepted("pending service loss",gone,3);
  await begin(empty,first);
  const pending = await view();
  await verify("unconfirmed R is read only",!pending.stop && !pending.offline && pending.revision === "rev "+R,2);
  await poll(discarded);
  await accepted("same R binds task",discarded,3);
  await begin(empty,discarded,stopping(first));
  await poll(discarded);
  await accepted("direct acceptance binds task",discarded,2);
  assert.deepEqual(errors,[]);
  console.log("E9 execution Stop: " + (cases-failures.length) + "/" + cases + " snapshot checks");
  assert.deepEqual(failures,[]);
}

async function main() {
  const browser = await chromium.launch({channel:"chrome", headless:true, args:["--mute-audio","--disable-background-networking"]});
  try {
    await check(await browser.newPage({serviceWorkers:"block"}));
  } finally {
    await browser.close();
  }
}
main().catch(error => {console.error(error); process.exitCode = 1;});

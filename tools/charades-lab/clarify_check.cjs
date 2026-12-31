// Exercise automatic end-of-speech, the local clarification loop and approval gates.
// Real loopback HTTP and DOM. All media, voices and model outputs are synthetic.
"use strict";
const assert = require("node:assert/strict");
const {spawn} = require("node:child_process");
const {once} = require("node:events");
const {chromium} = require("playwright-core");

const bothWays = ([a,b]) => [[a,b],[b,a]];
const conflicts = [
  ["把标题改成红色","把备注改成红色"],
  ["把长度提示改成红色","把重名提示改成红色"],
  ["给标题加个长度限制","给备注加个长度限制"],
  ["把搜索框改成灰色","把输入框改成灰色"],
].flatMap(bothWays);
const corrections = bothWays(["给页首加个帮助链结","给页首加个帮助链接"]);
const readings = [...conflicts,...corrections];

const fixture = String.raw`
import sys, threading
from project import ProjectLab
from project_server import ProjectServer
from test_vite_flow import APP, ViteFlowTests

f = ViteFlowTests()
try:
    f.setUp()
    f.query.side_effect = AssertionError("Unexpected Codex call")
    f.lab = ProjectLab(f.project, realtime="local")
    f.addCleanup(f.lab.close)
    readings = dict(${JSON.stringify(readings)})
    phrases = iter(["十个字福", "今天晴天", "请再看看", "很长的输入", "回滚", "十五个字符",
                    "聊聊天气", "明天呢", "提醒延迟十秒", "分钟", *readings, "十五个字符", "推荐上限", "十五个字符", "聊聊天气",
                    "十个字福", "限制新增任务名称的长度", "十个字福", "你觉得呢", "改成十二个",
                    "确认", "提交", "现在什么进度", "十四个字符", "改成十六个字福", "改成十八个",
                    "再看看", "先停下", "再看看", "结束对话", "再看看", "再提个建议",
                    "改成二十个", "改成十八个", "标题改成十二个字", "十五个字符", "再提个建议",
                    "给页首加个帮助链结", "给页首加个帮助链结", "标题最多十五个字符，超限显示红字", "十六",
                    "十五个字符", "给页首加个帮助链结", *readings])
    question = "任务名称最多几个字符？"
    def decode(pcm):
        global current
        current = next(phrases)
        return current
    def relisten(pcm):
        return {"提醒延迟十秒":"提醒延迟十分钟", "标题最多十五个字符，超限显示红字":"标题最多五十个字符，超限显示红字",
                "请再看看":"确认提交", "十个字福":"十个字符", "十五个字符":"五十个字符",
                **readings,
                "改成十六个字福":"改成十六个字符"}.get(current, current)
    def model(*args, **kwargs):
        assert not f.lab.selected and f.lab.task is None
        text = kwargs["text"]
        if text == "聊聊天气":
            assert not kwargs["history"]
            yield "早上晴天"
        elif text == "明天呢":
            assert kwargs["history"] == [("聊聊天气","早上晴天")]
            yield "明天也晴"
        elif text == "推荐上限":
            yield "十五个字符比较合适。"
        elif text in readings:
            if text == "给页首加个帮助链接":
                assert kwargs["history"] == [("聊聊天气","早上晴天"), ("明天呢","明天也晴"), ("提醒延迟十分钟","十分钟后提醒")]
            yield "模型收到" + text
        else:
            assert text == "提醒延迟十分钟" and len(kwargs["history"]) == 2
            yield "十分钟后提醒"
    def clarify(notes, previous, scope, turn):
        assert scope == APP and f.lab.task is None and not f.query.called
        text, = notes
        if text == "标题最多十六个字符，超限显示红字":
            return None, "已收到完整要求。", None
        if text.startswith("给页首"):
            return None, "请说明链接指向哪里。", None
        if text == "标题改成十二个字":
            return dict(reversed(list(previous.items()))), "没有匹配的字段。", None
        if text == "改成二十个":
            raise ValueError("synthetic model failure")
        if previous is None:
            assert text == "限制新增任务名称的长度"
            card = dict(scope=scope, goal=text, behavior="", non_goals="不改布局",
                        acceptance="", question=question)
            return card, question, None
        if text in ("再看看", "再提个建议"):
            return None, "可以先试试现在的效果。", None
        if text == "你觉得呢":
            assert previous["behavior"] == "最多10个字符"
            return None, "建议标出输入上限。", None
        if text == "十四个字符":
            assert previous["behavior"] == "最多12个字符"
            limit = 14
        elif text == "改成十六个字福":
            assert previous["behavior"] == "最多14个字符"
            limit = 16
        elif text == "改成十八个":
            if previous["behavior"] == "最多18个字符":
                return None, "无需重复修改。", None
            assert previous["behavior"] == "最多16个字符"
            limit = 18
        elif text == "十个字符":
            assert previous["question"] == question
            limit = 10
        else:
            assert text == "改成十二个" and previous["behavior"] == "最多10个字符"
            limit = 12
        behavior = f"最多{limit}个字符"
        return dict(previous, behavior=behavior, acceptance=f"拒绝{limit+1}个字符",
                    question=""), "已订正。" if limit == 12 else behavior, None
    model.draft = model
    model.clarify = clarify
    with ProjectServer(f.lab, decode, model, relisten=relisten,
                       captions=lambda: lambda pcm: "批准执行") as server:
        # EOF from the parent is reliable even during Python finalizers.
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(server.origin + "/", flush=True)
        sys.stdin.buffer.read()
        server.shutdown()
finally:
    f.doCleanups()
`;

async function test(p, url) {
  const actions = [], turns = [], preferred = [], checks = [], answers = [], chats = [], errors = [];
  p.setDefaultTimeout(12000);
  p.on("pageerror", error => errors.push(error.message));
  let release, queued, waitCancel = false, delayQuestion = false, releaseQuestion, received, cancelStarted, releaseCancel;
  const receivedQuestion = new Promise(done => { received = done; });
  const holdQuestion = new Promise(done => { releaseQuestion = done; });
  const cancelling = new Promise(done => { cancelStarted = done; });
  const holdCancel = new Promise(done => { releaseCancel = done; });
  const hold = new Promise(done => { release = done; });
  const started = new Promise(done => { queued = done; });
  await p.route("**/*", async route => {
    const req = route.request();
    if (!req.url().startsWith(url)) {
      errors.push("unexpected origin");
      return route.abort();
    }
    if (req.url() === url+"realtime/confirm") {
      errors.push("unexpected approval");
      return route.abort();
    }
    const preference = req.headers()["x-lab-prefer-asr"];
    if (preference !== undefined) {
      assert.equal(req.url(),url+"realtime/turn");
      assert.equal(req.headers()["x-lab-notes"],"1");
      preferred.push(preference);
    }
    if (req.url() === url+"realtime/turn") {
      const h = req.headers();
      checks.push(h["x-lab-asr-check"]);
      if (h["x-lab-asr-chat"]) {
        assert(!h["x-lab-notes"] && !h["x-lab-voice"] && !preference);
        chats.push(h["x-lab-turn"]);
      }
      if (h["x-lab-asr-answer"]) {
        assert(!h["x-lab-voice"] && !h["x-lab-partial"]);
        answers.push(h["x-lab-asr-answer"]);
      }
      if (h["x-lab-asr-check"]) assert(!h["x-lab-voice"] && !preference);
      turns.push([h["x-lab-notes"], h["x-lab-width"], h["x-lab-height"]]);
    }
    if (delayQuestion && req.url() === url+"realtime/turn") {
      delayQuestion = false;
      const response = await route.fetch();
      received();
      await holdQuestion;
      return route.fulfill({response});
    }
    if (waitCancel && req.url() === url+"realtime/cancel") {
      cancelStarted();
      await holdCancel;
    }
    if (req.url() === url+"action") {
      actions.push(req.postDataJSON());
      if (actions.at(-1).action === "select" && actions.length === 1) return route.continue();
      if (actions.at(-1).action !== "clarify") return route.abort();
      if (actions.length === 5) {
        queued();
        await hold;
      }
      if (actions.length === 7) {
        await route.fetch(); // Server wrote a card. Only the acknowledgement was lost.
        return route.abort();
      }
    }
    return route.continue();
  });
  await require("./speech_fixture.cjs")(p);
  await p.addInitScript(() => {
    window.AudioWorkletNode = class extends AudioWorkletNode {
      constructor(...args) { super(...args); window.input = this.port; }
    };
    window.spoken = [];
    window.stopped = [];
    window.SpeechSynthesisUtterance = class { constructor(text) { this.text = text; } };
    let current;
    Object.defineProperty(window, "speechSynthesis", {value:{
      getVoices: () => [{lang:"zh-CN",localService:true}],
      speak(line) {
        window.spoken.push(line.text);
        current = line;
        window.line = line;
        line.onstart();
        // Finish conflict prompts, but keep the first question open for interruption.
        if (line.text.startsWith("两次转写有差异") ||
            (window.spoken.length > 1 && !line.text.includes("先试试"))) {
          current = null;
          line.onend();
        }
      },
      cancel() {
        if (current) { window.stopped.push(current.text); current = null; }
      },
    }});
  });
  await p.goto(url);
  const field = id => p.locator("#"+id);
  const see = (id, hasText) => field(id).filter({hasText}).waitFor();
  const pair = async (raw, label) => {
    assert.equal(await field("rtOriginal").isVisible(), !!label);
    assert.equal(await field("rtResult").textContent(), label);
    assert.equal(await field("rtHeard").textContent(), raw);
  };
  const state = () => p.evaluate(async () => (await fetch("/state", {
    headers:{"X-Lab-Token":document.querySelector('meta[name="lab-token"]').content},
  })).json());
  const say = async (end = false, frames = 17, queued = false) => {
    const before = actions.length;
    await p.evaluate(() => window.input.onmessage({data:new Float32Array(320*17).fill(.18)}));
    await see("rtCaption","批准执行");
    if (frames > 17)
      await p.evaluate(n => window.input.onmessage({data:new Float32Array(320*n).fill(.18)}),frames-17);
    assert.equal(actions.length,before);
    assert.equal(await p.locator("#approve:enabled:visible").count(),0);
    // Push the selected pause in PCM time. No manual submit or organize command.
    await p.evaluate(() => window.input.onmessage({data:new Float32Array(320*125)}));
    if (queued) return;
    if (end) await field("rtMic:enabled").waitFor({timeout:4000});
    else await p.locator('#rtPanel[data-status="ready"]').waitFor();
  };
  await p.evaluate(() => { fixture.mode = "play"; });
  await field("rtPause").selectOption("2400");
  const prefer = field("rtPreferASR");
  async function checkObjects(chat) {
    const before = await state(), sent = actions.length, requests = chat ? chats : preferred;
    const start = requests.length, spoken = await p.evaluate(() => window.spoken.length);
    const notice = "两次转写有差异，本句未采用。请只说明有分歧的条件。";
    await field("rtRead").check();
    for (const [raw,second] of conflicts) {
      await say();
      await pair(raw,"两份转写有差异");
      assert.equal(await field("rtRelisten").innerText(),second);
      assert.equal(await field("rtReply").innerText(),notice);
      assert.equal(await field("rtNotes").textContent(),"");
      assert.equal(actions.length,sent);
      await p.waitForTimeout(700); // Let the 650 ms echo guard expire before the next turn.
    }
    await field("rtRead").uncheck();
    const after = await state();
    for (const key of ["revision","spec","selected","phase"]) assert.deepEqual(after[key],before[key]);
    assert.deepEqual(await p.evaluate(n => window.spoken.splice(n),spoken),conflicts.map(() => notice));
    for (const [raw,second] of corrections) {
      const n = actions.length;
      await say();
      await see("rtReply",chat ? "模型收到" + second : "链接指向哪里");
      await pair(raw,chat ? "两份转写有差异" : "未更新");
      assert.equal(await field("rtRelisten").innerText(),second);
      assert.deepEqual(actions.slice(n).map(a => [a.action,a.notes]),chat ? [] : [["clarify",[second]]]);
    }
    assert.equal(requests.length-start,readings.length);
  }
  // Unselected speech defaults to local dialogue. Comparison is explicit.
  const beforeCheck = await state();
  assert.deepEqual(beforeCheck.selected,[]);
  await field("rtAuto").check();
  await prefer.check();
  await see("rtASRStatus","本机对话");
  const compare = field("rtCompareOnly");
  await compare.check({timeout:2000});
  assert.match(await field("rtASRStatus").innerText({timeout:1500}),/仅试用/);
  await field("rtMic:enabled").click();
  await field("rtLevel").waitFor();
  await see("rtRetry","丢弃重说");
  assert(!await field("rtProgress").isVisible());
  assert(!await field("rtApproval").isVisible());
  await see("rtASRStatus","仅试用");
  await say();
  await see("rtRelisten","十个字符");
  await pair("十个字福","两份转写有差异");
  assert(!await field("rtLedger").isVisible());
  await say();
  await pair("今天晴天","两份转写一致");
  assert(!await field("rtSecond").isVisible());
  await say();
  await pair("请再看看","本句仅有原始转写");
  await say(false,650);
  await pair("很长的输入","两份转写有差异");
  await see("rtASRStatus","2 段");
  await see("rtRelisten","很长的输入很长的输入");
  await say();
  await see("rtReply","试用");
  assert(!await field("rtUndoPanel").isVisible());
  await field("rtRetry").click();
  await see("rtReply","已丢弃");
  await say();
  await pair("十五个字符","两份转写有差异");
  await see("rtRelisten","五十个字符");
  await field("rtEnd").click();
  await field("rtMic:enabled").waitFor();
  assert.equal(await field("rtRelisten").textContent(),"");
  assert(!await prefer.isChecked());
  assert.equal((await state()).revision,beforeCheck.revision);
  assert.equal(await field("rtNotes").textContent(),"");
  assert.deepEqual(actions,[]);
  assert.deepEqual(preferred,[]);
  assert.deepEqual(checks,Array(6).fill("1"));
  assert.equal(turns.splice(0).length,6);
  await field("rtAuto").check();
  await prefer.check();
  assert(!await compare.isChecked());
  await field("rtMic:enabled").click();
  await field("rtLevel").waitFor();
  await field("rtRead").uncheck();
  await say();
  await see("rtReply","早上晴天");
  await say();
  await see("rtReply","明天也晴");
  await say();
  await see("rtReply","单位");
  await say();
  await see("rtReply","十分钟后提醒");
  await see("rtDetail","提醒延迟十分钟");
  await checkObjects(true);
  await say();
  await see("rtReply","数字");
  await field("rtRetry").click();
  await see("rtReply","已丢弃");
  await field("rtRead").check();
  await say();
  await p.waitForFunction(() => window.spoken.some(text => text.includes("比较合适")));
  await say(); // Simulate hearing the beginning of our own reply.
  await see("rtVoice","回声");
  assert(!await field("rtReplay").isVisible());
  assert.equal(await field("rtReply").textContent(),"");
  assert.equal(await p.evaluate(() => window.spoken.length),1);
  await field("rtEnd").click();
  await p.evaluate(() => { window.spoken.length = window.stopped.length = 0; });
  await p.waitForTimeout(700); // Let the 650 ms echo guard expire across microphone grants.
  await field("rtMic:enabled").waitFor();
  assert.equal(turns.splice(0).length,7+readings.length);
  assert.equal(chats.length,7+readings.length);
  assert.deepEqual(answers,[chats[2]]);
  await field("rtAuto").check();
  assert(!await prefer.isChecked());
  await field("rtMic:enabled").click();
  await field("rtLevel").waitFor();
  await field("rtRead").uncheck();
  await say();
  await see("rtReply","早上晴天");
  await field("rtEnd").click();
  await field("rtMic:enabled").waitFor();
  assert.deepEqual(turns.splice(0),[[undefined,"0","0"]]);
  assert.equal(chats.length,7+readings.length);
  assert.equal((await state()).revision,beforeCheck.revision);
  assert.deepEqual(actions,[]);
  await field("file").selectOption("src/App.jsx");
  await see("selection","src/App.jsx");
  assert.equal(actions.shift().action,"select");
  assert(!await prefer.isChecked());
  // Manual collection must preserve the first transcript, even with a suggestion.
  await field("rtAuto").check();
  await prefer.waitFor();
  assert(!await prefer.isChecked());
  await prefer.evaluate(box => box.click());
  assert(!await prefer.isChecked());
  await prefer.check();
  await field("rtCollect").check();
  assert(!await prefer.isVisible() && !await prefer.isChecked());
  await field("rtMic:enabled").click();
  await field("rtLevel").waitFor();
  await say();
  await see("rtNotes","十个字福");
  assert.equal(await field("rtRelisten").textContent(),"");
  assert.equal(actions.length,0);
  await field("rtEnd").click();
  await field("rtMic:enabled").waitFor();
  assert.deepEqual(turns.shift(),["1","0","0"]);
  await field("rtAuto").check();
  assert.equal(await field("rtCollect").isChecked(),false);
  await field("rtMic").click();
  await field("rtLevel").waitFor();

  await say();
  await see("question","任务名称最多几个字符");
  await p.waitForFunction(() => window.spoken.some(text => text.includes("最多几个字符")));
  await pair("限制新增任务名称的长度","待补充");
  await see("rtReply","任务名称最多几个字符");
  assert(!(await state()).actions.includes("approve"));
  // A speaker transient crosses the onset threshold but is not a new turn.
  await p.evaluate(() => {
    // Real worklet packets can straddle a 20 ms boundary (one extra window).
    for (const frames of [3,8,9]) {
      window.input.onmessage({data:new Float32Array(320*frames).fill(.03)});
      window.input.onmessage({data:new Float32Array(320*27)});
    }
  });
  assert.deepEqual(await p.evaluate(() => window.stopped),[]);
  assert.equal(turns.length,1);
  assert.equal(actions.length,1);
  await say();
  await see("rtRelisten","十个字符");
  await see("spec","最多10个字符");
  await field("approve:enabled").waitFor();
  await pair("十个字福","本机理解");
  await see("rtReply","最多10个字符");
  assert(await p.evaluate(() => window.stopped.some(text => text.includes("最多几个字符"))));
  const first = await state();
  assert.equal(first.spec.question,"");
  assert.equal(first.worktree,"");
  await say();
  await see("rtReply","建议标出输入上限");
  assert.equal(await field("rtRelisten").textContent(),"");
  await pair("你觉得呢","未更新");
  assert.deepEqual((await state()).spec,first.spec);
  await say();
  await see("spec","最多12个字符");
  await field("approve:enabled").waitFor();
  await pair("改成十二个","本机理解");
  await see("rtDetail","最多12个字符");
  await field("rtRetry").click();
  await pair("","");
  const updated = await state();
  assert.deepEqual(updated.previous,first.spec);
  assert.deepEqual(updated.spec,{...first.spec,behavior:"最多12个字符",acceptance:"拒绝13个字符"});

  for (const text of ["确认","提交","现在什么进度"]) {
    await say();
    await see("rtHeard",text);
    await pair(text,"");
  }
  const last = await state();
  assert.equal(last.revision,updated.revision);
  assert.equal(last.phase,"AWAITING_APPROVAL");
  assert.equal(last.worktree,"");
  assert.equal(last.commit,"");
  // Delay dispatch while the user continues. The new answer belongs to the next revision.
  await say();
  try {
    await started;
    await pair("十四个字符","待处理");
    await say();
    await pair("改成十六个字福","待处理");
    assert.equal(actions.length, 5);
  } finally { release(); }
  await see("spec","最多16个字符");
  await pair("改成十六个字福","本机理解");
  assert.equal(await field("rtRelisten").textContent(),"");
  await see("rtReply","最多16个字符");
  assert.equal(actions.length, 6);
  await field("approve:enabled").waitFor();
  // A lost receipt must never cause another implicit model call.
  await say();
  await field("rtOrganize:enabled").waitFor();
  await pair("改成十八个","未核实");
  await see("spec","最多18个字符");
  assert.equal(await field("rtDetail").textContent(),"");
  assert.equal(await field("approve").isEnabled(),false);
  assert.equal(actions.length,7);
  await field("rtEnd").click();
  await field("rtMic:enabled").waitFor();
  await pair("","");
  for (const id of ["rtHeard","rtReply","rtCaption","rtNotes"]) {
    assert.equal(await field(id).textContent(),"");
  }
  assert.equal(await p.evaluate(() => fixture.track.readyState),"ended");
  assert.deepEqual(turns,Array(10).fill(["1","0","0"]));
  const notes = ["限制新增任务名称的长度","十个字符","你觉得呢","改成十二个","十四个字符","改成十六个字福","改成十八个"];
  assert.equal(actions.length,notes.length);
  actions.forEach((data,i) => {
    assert(Number.isInteger(data.revision) && (!i || actions[i-1].revision < data.revision));
    assert.deepEqual(data,{action:"clarify",revision:data.revision,notes:[notes[i]]});
  });
  // A genuine stop or end spoken over a reply is not its acoustic echo.
  for (let n = 1; n <= 2; n++) {
    await field("rtAuto").check();
    await field("rtMic:enabled").click();
    await field("rtLevel").waitFor();
    await pair("","");
    await say();
    await p.waitForFunction(i => window.spoken.filter(line => line.includes("先试试")).length === i,n);
    await say(n === 2);
    if (n === 1) {
      await see("rtHeard","先停下");
      assert.match(await field("rtReply").textContent(), /没有可停止的任务/);
      await field("rtEnd").click();
    }
    await field("rtMic:enabled").waitFor();
    assert.equal(await p.evaluate(() => fixture.track.readyState),"ended");
  }
  assert.deepEqual(actions.slice(-2).map(a => a.notes), [["再看看"], ["再看看"]]);
  assert.equal(actions.length,9);
  assert.equal(await p.evaluate(() => window.stopped.filter(t => t.includes("先试试")).length),2);
  // Speaker mode is opt-in. Replay should not make a second request, open
  // a new track, or allow old worklet packets to become a fresh turn.
  await field("rtSpeaker").check();
  await field("rtAuto").check();
  await field("rtMic:enabled").click();
  await field("rtLevel").waitFor();
  await p.evaluate(() => { window.oldInput = input.onmessage; });
  await say();
  await see("rtReplay","打断朗读");
  assert.equal(await p.evaluate(() => fixture.track.enabled),false);
  const count = turns.length;
  const calls = await p.evaluate(() => fixture.calls);
  const missed = () => p.evaluate(() => {
    oldInput({data:new Float32Array(320*40).fill(.15)});
    oldInput({data:new Float32Array(320*125)});
  });
  await missed();
  await p.evaluate(() => line.onend());
  assert.equal(await p.evaluate(() => fixture.track.enabled),false);
  await p.waitForFunction(() => fixture.track.enabled);
  await missed();
  await see("rtReplay","完整重听");
  await field("rtReplay").click();
  assert.equal(await p.evaluate(() => fixture.track.enabled),false);
  assert.equal(await p.evaluate(() => line.text),"可以先试试现在的效果。");
  await field("rtReplay").click();
  await p.waitForFunction(() => fixture.track.enabled);
  await field("rtReplay").click();
  await p.evaluate(() => line.onerror());
  await see("rtVoice","朗读失败");
  await p.waitForFunction(() => fixture.track.enabled);
  assert.equal(turns.length,count);
  assert.equal(actions.length,10);
  assert.equal(await p.evaluate(() => fixture.calls),calls);
  await say();
  await see("rtReplay","打断朗读");
  assert.equal(actions.length,11);
  await p.evaluate(() => line.onend());
  await p.waitForFunction(() => fixture.track.enabled);
  await say();
  await field("rtOrganize:enabled").waitFor();
  await pair("改成二十个","整理失败");
  await field("rtClear").click();
  await pair("","");
  // Consultation preserves both the previous transcript and the card, even
  // if the same words happened to be spoken again.
  await say();
  await see("rtReply","无需重复修改");
  await pair("改成十八个","未更新");
  await p.waitForFunction(() => fixture.track.enabled);
  await say();
  await see("rtReply","没有匹配的字段");
  await pair("标题改成十二个字","未更新");
  await p.waitForFunction(() => fixture.track.enabled);
  const beforeConflict = await state(), sent = actions.length;
  await say();
  await pair("十五个字符","待重说");
  await see("rtRelisten","五十个字符");
  await see("rtReply","请再说一次");
  await p.waitForFunction(() => line.text.includes("请再说一次") && fixture.track.enabled);
  assert.doesNotMatch(await p.evaluate(() => line.text),/十五|五十/);
  assert.equal(actions.length,sent);
  assert.equal((await state()).revision,beforeConflict.revision);
  assert.equal(await field("rtNotes").textContent(),"");
  await say();
  await see("rtReply","先试试");
  assert.equal(await field("rtRelisten").textContent(),"");
  assert.deepEqual(actions.at(-1).notes,["再提个建议"]);
  await field("rtEnd").click();
  await field("rtMic:enabled").waitFor();
  await p.evaluate(() => line.onend());
  assert.equal(await p.evaluate(() => fixture.track.readyState),"ended");
  assert(!await field("rtReplay").isVisible());
  assert.equal(await field("rtRelisten").textContent(),"");
  assert.equal(actions.length,sent+1);
  // Only an explicit choice for this grant may request the preferred recognizer.
  assert.deepEqual(preferred,[]);
  for (const take of [true,false]) {
    await field("rtAuto").check();
    assert(!await prefer.isChecked());
    if (take) await prefer.check();
    await field("rtMic:enabled").click();
    await field("rtLevel").waitFor();
    assert(!await prefer.isVisible());
    await say();
    await see("rtReply","链接指向哪里");
    const raw = "给页首加个帮助链结", better = "给页首加个帮助链接";
    await pair(raw,"未更新");
    if (take) await see("rtASRStatus","两份转写有差异");
    assert.equal(await field("rtRelisten").textContent(),take ? better : "");
    assert.deepEqual(actions.at(-1).notes,[take ? better : raw]);
    await field("rtEnd").click();
    await field("rtMic:enabled").waitFor();
  }
  assert.deepEqual(preferred,["1"]);
  await field("rtAuto").check();
  await prefer.check();
  await field("rtMic:enabled").click();
  await field("rtLevel").waitFor();
  await field("rtRead").uncheck();
  const beforeGap = actions.length;
  await say();
  await see("rtReply","数字");
  assert.equal(actions.length,beforeGap);
  assert.equal(await p.locator("#approve:enabled:visible").count(),0);
  await say();
  await see("rtReply","已收到完整要求");
  assert.deepEqual(actions.at(-1).notes,["标题最多十六个字符，超限显示红字"]);
  assert.equal(await field("rtHeard").textContent(),"十六");
  assert.equal(answers.length,2);
  // Hold the question until the next utterance has already finished, then
  // hold the cancel POST. The second final must not overtake cancellation.
  delayQuestion = waitCancel = true;
  await say(false,17,true);
  const deadline = new Promise((_,fail) => {
    setTimeout(() => fail(Error("question/cancel handshake timed out")),10000).unref();
  });
  await Promise.race([receivedQuestion,deadline]);
  const beforeCancel = turns.length;
  await say(false,17,true);
  releaseQuestion();
  await Promise.race([cancelling,deadline]);
  await p.waitForTimeout(150);
  const duringCancel = turns.length;
  releaseCancel();
  assert.equal(duringCancel,beforeCancel);
  await see("rtReply","链接指向哪里");
  assert.equal(answers.length,2);
  assert.equal(turns.length,beforeCancel+1);
  await checkObjects(false);
  await field("rtEnd").click();
  assert(checks.slice(6).every(header => header === undefined));
  assert.deepEqual(errors,[]);
  console.log("PASS hands-free clarification, barge-in, short answers, talk, correction and approval boundaries");
}

(async () => {
  const server = spawn("python3",["-B","-c",fixture],{cwd:__dirname,stdio:["pipe","pipe","inherit"]});
  const exited = once(server,"exit");
  let browser;
  try {
    const [data] = await Promise.race([once(server.stdout,"data"),exited]);
    const url = String(data).trim();
    assert.match(url,/^http:\/\/127\.0\.0\.1:\d+\/$/);
    browser = await chromium.launch({channel:"chrome",headless:true,args:["--mute-audio"]});
    await test(await browser.newPage(),url);
  } finally {
    server.stdin.end();
    await browser?.close();
    await exited;
  }
})().catch(err => { console.error(err); process.exitCode=1; });

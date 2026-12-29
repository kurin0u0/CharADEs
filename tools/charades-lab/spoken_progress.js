"use strict";

// The player never receives CLI output, user content or project paths as progress.
function makeSpokenProgress(speaker) {
  const messages = new Map([
    ["drafting", "正在整理需求。"], ["spec", "需求已整理，请核对。"],
    ["preparing", "正在核对工作区。"], ["coding", "正在生成代码。"],
    ["candidate", "候选已生成，请核对后再运行。"], ["preview", "正在验证预览。"],
    ["restoring", "正在回退。"], ["ready", "预览已就绪。"],
    ["restored", "已恢复上一版。"], ["stopping", "正在等待退出。"],
    ["cancelled", "任务已取消。"], ["failed", "本轮未完成，请检查状态。"],
    ["committed", "已提交到本地任务分支。"],
  ]);
  let seen, pending, settling, progress = false, blocked = false, enabled = false;

  function interrupt() {
    pending = null;
    progress = false;
    if (speaker.active) {
      // Native speech cancellation can also cancel a replacement queued in the same tick.
      // Wait before starting the newest cue. A later interrupt clears pending immediately.
      clearTimeout(settling);
      settling = setTimeout(() => { settling = undefined; drain(); }, 120);
      speaker.stop();
    }
  }

  function enable(value) {
    enabled = value;
    pending = null;
    if (progress) interrupt();
  }

  function drain() {
    if (!pending || settling !== undefined || blocked || speaker.active || !enabled || document.hidden) return;
    const next = pending;
    pending = null;
    if (performance.now() - next.at > 5000) return;
    progress = true;
    if (!speaker.speak(next.text, {onFinish: () => { progress = false; }})) progress = false;
  }

  function sync(state, hold) {
    const key = [state.voice_scope, state.revision, state.milestone].join("/");
    blocked = hold;
    const text = messages.get(state.milestone);
    if (key !== seen) {
      // Drop intermediate states if a newer one arrives before a reply ends.
      if (progress) interrupt();
      pending = seen && enabled && text ? {text, at:performance.now()} : null;
      seen = key;
    }
    drain();
    return text || "";
  }

  function answer(text, onFinish) {
    if (progress) interrupt();
    return speaker.speak(text, {onFinish(ok) { onFinish?.(ok); drain(); }});
  }
  function silenceAnswer() {
    if (!progress && speaker.active) interrupt();
  }
  return {enable, sync, interrupt, answer, silenceAnswer};
}

import React, {useRef, useState} from "react";
import {createRoot} from "react-dom/client";
import "./style.css";

function Sample() {
  const [hint, setHint] = useState("");
  const timer = useRef();
  React.useEffect(() => {
    // Only a fixed readiness marker. No data, text, timings or action requests.
    window.parent.postMessage("charades:sample-mounted", "*");
    return () => clearTimeout(timer.current);
  }, []);
  function flash(text) {
    clearTimeout(timer.current);
    setHint(text);
    timer.current = setTimeout(() => setHint(""), 720);
  }
  return <main>
    <p>任务清单　/　演示数据</p>
    <h1>新增任务</h1>
    <div className="field">整理下一次产品评审</div>
    <div role="alert">{hint}</div>
    <div className="actions">
      <button onClick={() => flash("任务名称过长")}>触发超长</button>
      <button onClick={() => flash("任务名称已存在")}>触发重名</button>
    </div>
  </main>;
}

createRoot(document.getElementById("root")).render(<Sample />);

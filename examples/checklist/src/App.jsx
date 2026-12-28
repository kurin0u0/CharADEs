import React, { useState } from "react"

const tasks = [
  ["核对语音转写", "检查名称、数字和单位", "M9 6a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0z M5 11a7 7 0 0 0 14 0 M12 18v3m-3 0h6"],
  ["确认 Spec 范围", "对照需求检查目标和文件列表", "M6 3h9l4 4v14H5V3z M14 3v5h5 M9 12h6m-6 4h4"],
  ["试用关键交互", "点击控件，再试一次撤销", "M5 4l5 16 3-7 7-3z M14 14l6 6"],
  ["检查最终 Diff", "排除与需求无关的改动", "M6 4v12m0 0a3 3 0 1 0 0 6 3 3 0 0 0 0-6 M18 8a3 3 0 1 0 0-6 3 3 0 0 0 0 6v1a6 6 0 0 1-6 6H9"],
]

export default function App() {
  const [done, setDone] = useState([])
  const [filter, setFilter] = useState("全部")
  const allDone = done.length === tasks.length
  const visible = tasks.filter(([name]) => filter === "全部" || done.includes(name) === (filter === "已完成"))

  function toggle(name) {
    setDone(current => current.includes(name) ? current.filter(item => item !== name) : [...current, name])
  }

  return (
    <main>
      <header>
        <div>
          <div className="brand">
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 1v22M1 12h22M4 4l16 16M20 4L4 20" /></svg>
            CharADEs
          </div>
          <h1>试用清单</h1>
        </div>
        <output aria-label="完成进度">
          <svg viewBox="0 0 80 80" aria-hidden="true">
            <circle cx="40" cy="40" r="36" />
            <circle cx="40" cy="40" r="36" pathLength="100" strokeDasharray={100 * done.length / tasks.length + " 100"} />
          </svg>
          <b>{done.length}</b> / {tasks.length}
        </output>
      </header>
      <nav aria-label="筛选事项">
        {["全部", "待办", "已完成"].map(item => (
          <button key={item} aria-pressed={filter === item} onClick={() => setFilter(item)}>{item}</button>
        ))}
        <button className="complete-all" onClick={() => setDone(allDone ? [] : tasks.map(([name]) => name))}>
          {allDone ? "全部重置" : "全部完成"}
        </button>
      </nav>
      <ul>
        {visible.map(([name, hint, icon]) => (
          <li key={name}>
            <label>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d={icon} /></svg>
              <span>{name}<small>{hint}</small></span>
              <input type="checkbox" aria-label={name} checked={done.includes(name)} onChange={() => toggle(name)} />
            </label>
          </li>
        ))}
      </ul>
      {!visible.length && <p role="status">{filter === "待办" ? "全部检查完毕" : "还没有完成的事项"}</p>}
    </main>
  )
}

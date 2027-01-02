// Parse only. Never load the project's modules, configuration or runtime.
const ts = require("./vite/node_modules/typescript");
const [source, limit] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));

function check(condition) {
  if (!condition) process.exit(1);
}

function parse(text) {
  const file = ts.createSourceFile("form.jsx", text, ts.ScriptTarget.Latest, true, ts.ScriptKind.JSX);
  check(!file.parseDiagnostics.length && !file.pragmas.size);
  return file;
}

check((limit === 10 || limit === 20) && !/[\r\u2028\u2029]/.test(source));
const labels = ["任务名称过长", "任务名称已存在"];
for (const label of labels) check(source.split(label).length === 2);
const file = parse(source);

// Explicit allowlist for #111. The whole tree binds the only Form to the only
// render call, including state, submit, return and both alerts. Extra statements,
// shadowing, dead branches or alternate roots must not pass a subtree search.
const direct = parse(`
import React, {useState} from "react";
import {createRoot} from "react-dom/client";
const maxLength = ${limit};
function Form() {
  const [notice, setNotice] = useState("");
  function submit(event) {
    event.preventDefault();
    const field = event.currentTarget.elements.task;
    setNotice(field.value);
    field.value = "";
    field.focus();
    setTimeout(() => setNotice(""), 720);
  }
  return <form onSubmit={submit}>
    <input name="task"/><button>新增</button>
    <div style={{color: "red", fontSize: 16, height: 24}}>
      {notice.length > maxLength ?
        <span role="alert">任务名称过长</span> :
        notice === "已有任务" ?
        <span role="alert">任务名称已存在</span> : null}
    </div>
  </form>;
}
createRoot(document.getElementById("root")).render(<Form/>);
`);

function children(node) {
  return node.getChildren().filter(n =>
    n.kind !== ts.SyntaxKind.SemicolonToken && !(ts.isJsxText(n) && n.containsOnlyTriviaWhiteSpaces));
}

const lines = [];
function compare(actual, expected) {
  check(actual.kind === expected.kind);
  if (actual === file.statements[2] || (ts.isJsxText(actual) && labels.includes(actual.text))) {
    // Report line numbers from the submitted JSX, counting LF as Git does.
    check(!actual.getText(file).includes("\n"));
    lines.push(source.slice(0, actual.getStart(file)).split("\n").length);
  }
  if (ts.isStringLiteral(actual)) {
    // Allow either quote style, not escapes or an expression in place of a literal.
    check(actual.getText(file).slice(1, -1) === expected.text);
  } else if (ts.isJsxText(actual)) {
    check(actual.text === expected.text);
  } else if (ts.isToken(actual)) {
    check(actual.getText(file) === expected.getText(direct));
  } else {
    const a = children(actual), b = children(expected);
    check(a.length === b.length);
    a.forEach((node, i) => compare(node, b[i]));
  }
}

compare(file, direct);
check(lines.length === 3);
process.stdout.write(JSON.stringify(lines));

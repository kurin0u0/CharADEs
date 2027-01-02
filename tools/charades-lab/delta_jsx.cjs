// Parse the isolated, direct JSX branches only. No module resolution or evaluation.
const ts = require("./vite/node_modules/typescript");
const [source, limit] = JSON.parse(require("node:fs").readFileSync(0, "utf8"));
const file = ts.createSourceFile("form.jsx", source, ts.ScriptTarget.Latest, true, ts.ScriptKind.JSX);
const labels = ["任务名称过长", "任务名称已存在"];

function check(condition) {
  if (!condition) process.exit(1);
}

function line(node) {
  // Count LF as Git does. Don't accept declarations split over several diff lines.
  check(!node.getText(file).includes("\n"));
  return source.slice(0, node.getStart(file)).split("\n").length;
}

function alert(node, label) {
  check(ts.isJsxElement(node) && node.children.length === 1);
  const tag = node.openingElement;
  const attrs = tag.attributes.properties;
  check(tag.tagName.getText(file) === "span" && attrs.length === 1);
  const role = attrs[0];
  check(ts.isJsxAttribute(role) && role.name.getText(file) === "role" &&
    role.initializer && ts.isStringLiteral(role.initializer) && role.initializer.text === "alert");
  const text = node.children[0];
  check(ts.isJsxText(text) && text.text === label);
  return line(text);
}

check(!file.parseDiagnostics.length && !/[\r\u2028\u2029]/.test(source));
for (const label of labels) check(source.split(label).length === 2);

const names = [];
function visit(node) {
  if (ts.isIdentifier(node) && node.text === "maxLength") names.push(node);
  ts.forEachChild(node, visit);
}
visit(file);
check(names.length === 2);
const [binding, use] = names;
const decl = binding.parent;
check(ts.isVariableDeclaration(decl) && decl.name === binding && !decl.type && !decl.exclamationToken &&
  ts.isVariableDeclarationList(decl.parent) && decl.parent.declarations.length === 1 &&
  (decl.parent.flags & ts.NodeFlags.Const) && ts.isVariableStatement(decl.parent.parent) &&
  decl.parent.parent.parent === file && decl.initializer && ts.isNumericLiteral(decl.initializer) &&
  decl.initializer.getText(file) === String(limit));

const guard = use.parent;
const branch = guard.parent;
check(ts.isBinaryExpression(guard) && guard.operatorToken.kind === ts.SyntaxKind.GreaterThanToken &&
  guard.right === use && ts.isPropertyAccessExpression(guard.left) && !guard.left.questionDotToken &&
  guard.left.name.text === "length" && ts.isIdentifier(guard.left.expression));
check(ts.isConditionalExpression(branch) && branch.condition === guard &&
  ts.isJsxExpression(branch.parent) && ts.isJsxElement(branch.parent.parent));
// A detached example or string containing JSX is not evidence for the form.
const container = branch.parent.parent;
const form = container.parent;
check(ts.isJsxElement(form) && form.openingElement.tagName.getText(file) === "form" &&
  ts.isReturnStatement(form.parent) && ts.isBlock(form.parent.parent) &&
  ts.isFunctionDeclaration(form.parent.parent.parent) && form.parent.parent.parent.parent === file);
const other = branch.whenFalse;
check(ts.isConditionalExpression(other) && other.whenFalse.kind === ts.SyntaxKind.NullKeyword);
const match = other.condition;
check(ts.isBinaryExpression(match) && match.operatorToken.kind === ts.SyntaxKind.EqualsEqualsEqualsToken &&
  ts.isIdentifier(match.left) && match.left.text === guard.left.expression.text &&
  ts.isStringLiteral(match.right) && match.right.text.length > 0 && match.right.text.length <= limit);

process.stdout.write(JSON.stringify([
  line(decl.parent.parent), alert(branch.whenTrue, labels[0]), alert(other.whenTrue, labels[1]),
]));

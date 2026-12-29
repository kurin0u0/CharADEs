// In-memory evidence from approved baseline blobs. Never import target modules,
// consult their tsconfig, resolve on disk or send expressions back to the UI.
import { posix } from "node:path";
import ts from "typescript";

const verbs = new Set(["GET", "POST", "PATCH", "DELETE"]);
const literal = node => node && ts.isStringLiteralLike(node) ? node.text : null;
const valid = path => path && path.length <= 180 &&
  /^(?:\/(?:[\w-]+|:[a-zA-Z_]\w*))+$/.test(path);
const modifier = (node, kind) => node.modifiers?.some(m => m.kind === kind);

function check(value) {
  if (!value) throw Error("Unsupported route map");
}

function walk(node, visit) {
  visit(node);
  ts.forEachChild(node, child => walk(child, visit));
}

// Use TS's binder to distinguish imports from shadowing parameters and locals.
function parse(files) {
  const sources = new Map();
  for (const [file, text] of Object.entries(files)) {
    if (!/\.(?:[jt]sx?|mjs)$/.test(file) || file.endsWith(".d.ts")) continue;
    const src = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
    check(!src.parseDiagnostics.length);
    sources.set(file, src);
  }
  const options = {noLib:true, noResolve:true, types:[], allowJs:true, moduleDetection:ts.ModuleDetectionKind.Force};
  const checker = ts.createProgram([...sources.keys()], options, {
    getSourceFile: file => sources.get(file), getDefaultLibFileName: () => "",
    getCurrentDirectory: () => "", getCanonicalFileName: file => file, useCaseSensitiveFileNames: () => true,
    readFile: () => undefined, fileExists: () => false, getNewLine: () => "\n"
  }).getTypeChecker();
  function declaration(id) {
    const ds = id && ts.isIdentifier(id) && checker.getSymbolAtLocation(id)?.declarations;
    return ds?.length === 1 ? ds[0] : null;
  }
  return {sources, declaration};
}

function imported(decl, module, name) {
  return decl && ts.isImportSpecifier(decl) && !decl.isTypeOnly && !decl.parent.parent.isTypeOnly &&
    (decl.propertyName ?? decl.name).text === name && decl.parent.parent.parent.moduleSpecifier.text === module;
}

function handler(node, declaration) {
  const decl = declaration(node);
  if (decl && ts.isFunctionDeclaration(decl)) node = decl;
  if (decl && ts.isVariableDeclaration(decl) && decl.parent.flags & ts.NodeFlags.Const &&
      decl.initializer && (ts.isArrowFunction(decl.initializer) || ts.isFunctionExpression(decl.initializer))) {
    node = decl.initializer;
  }
  if (ts.isArrowFunction(node) || ts.isFunctionDeclaration(node) || ts.isFunctionExpression(node)) {
    const body = node.body;
    const expr = body && ts.isBlock(body) ?
      (body.statements.length === 1 && ts.isReturnStatement(body.statements[0]) && body.statements[0].expression) : body;
    if (expr && ts.isCallExpression(expr) && ts.isPropertyAccessExpression(expr.expression) &&
        expr.expression.name.text === "fetch") return expr.expression.expression;
  }
  return node;
}

function endpoints(src, declaration) {
  check(src);
  let app;
  for (const stmt of src.statements) {
    if (ts.isImportDeclaration(stmt) || ts.isExportDeclaration(stmt)) {
      if (stmt.moduleSpecifier && !(stmt.isTypeOnly || stmt.importClause?.isTypeOnly)) {
        check(/^(?:node:|@?[\w-])/.test(stmt.moduleSpecifier.text));
      }
    }
    if (ts.isExportAssignment(stmt) || modifier(stmt, ts.SyntaxKind.DefaultKeyword)) {
      check(!app && !stmt.isExportEquals);
      app = handler(stmt.expression ?? stmt, declaration);
    }
  }
  check(app);
  walk(src, node => {
    check(!ts.isImportEqualsDeclaration(node));
    if (ts.isCallExpression(node)) check(node.expression.kind !== ts.SyntaxKind.ImportKeyword &&
      !(ts.isIdentifier(node.expression) && node.expression.text === "require"));
  });
  const binding = declaration(app);
  if (binding) check(ts.isVariableDeclaration(binding) && binding.parent.flags & ts.NodeFlags.Const);
  const routes = [];
  function chain(node, initial) {
    const calls = [];
    while (node && ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
      calls.push(node);
      node = node.expression.expression;
    }
    if (initial) {
      check(node && ts.isNewExpression(node) && imported(declaration(node.expression), "hono", "Hono"));
    } else if (!binding || declaration(node) !== binding) return;
    for (const call of calls.reverse()) {
      const name = call.expression.name.text;
      if (["use", "notFound", "onError", "options", "put"].includes(name)) continue;
      const method = name.toUpperCase(), path = literal(call.arguments[0]);
      check(verbs.has(method) && name === method.toLowerCase() && call.arguments.length >= 2);
      if (path === "/" || (valid(path) && !path.startsWith("/:") && !path.startsWith("/api/"))) continue;
      check(valid(path) && path.startsWith("/api/") && routes.length < 64);
      routes.push({method, path, callers:[]});
    }
  }
  chain(binding ? binding.initializer : app, true);
  for (const stmt of src.statements) if (ts.isExpressionStatement(stmt)) chain(stmt.expression, false);
  check(routes.length);
  return routes;
}

function resolve(file, request, modules) {
  if (!/^\.{1,2}\//.test(request)) return;
  const path = posix.join(posix.dirname(file), request);
  if (modules.has(path)) return path;
  const matches = [".ts",".tsx",".js",".jsx"].flatMap(ext => [path+ext, path+"/index"+ext])
    .filter(name => modules.has(name));
  if (matches.length === 1) return matches[0];
}

function env(node, key) {
  return ts.isPropertyAccessExpression(node) && node.name.text === key &&
    ts.isPropertyAccessExpression(node.expression) && node.expression.name.text === "env" &&
    ts.isMetaProperty(node.expression.expression) && node.expression.expression.keywordToken === ts.SyntaxKind.ImportKeyword;
}

function rpcClient(binding, declaration) {
  if (!binding || !ts.isVariableDeclaration(binding) || !(binding.parent.flags & ts.NodeFlags.Const)) return false;
  const init = binding.initializer;
  if (!init || !ts.isCallExpression(init) || !imported(declaration(init.expression), "hono/client", "hc")) return false;
  let base = init.arguments[0];
  const alias = declaration(base);
  if (alias && ts.isVariableDeclaration(alias) && alias.parent.flags & ts.NodeFlags.Const) base = alias.initializer;
  if (base && ts.isBinaryExpression(base) && base.operatorToken.kind === ts.SyntaxKind.QuestionQuestionToken &&
      literal(base.right) === "") base = base.left;
  return base && (["", "/"].includes(literal(base)) || env(base, "VITE_API_URL") || env(base, "BASE_URL"));
}

function request(call, declaration, clients) {
  const callee = call.expression;
  if (ts.isIdentifier(callee) && callee.text === "fetch" && !declaration(callee)) {
    let [url, init] = call.arguments;
    if (!url) return;
    let method = "GET";
    if (init) {
      if (!ts.isObjectLiteralExpression(init)) return;
      for (const prop of init.properties) {
        if (!prop.name || ts.isComputedPropertyName(prop.name)) return;
        if (prop.name.text === "method") {
          if (!ts.isPropertyAssignment(prop) || !literal(prop.initializer)) return;
          method = prop.initializer.text.toUpperCase();
        }
      }
    }
    let prefix = "";
    if (ts.isBinaryExpression(url) && url.operatorToken.kind === ts.SyntaxKind.PlusToken && env(url.left, "BASE_URL")) {
      prefix = "/";
      url = url.right;
    }
    let path = literal(url);
    if (ts.isTemplateExpression(url)) {
      path = url.head.text;
      for (const {expression, literal:tail} of url.templateSpans) {
        path += (!path && env(expression, "BASE_URL") ? "/" : ":param") + tail.text;
      }
    }
    if (path) return {method, path:(prefix + path).split(/[?#]/, 1)[0]};
  } else if (ts.isPropertyAccessExpression(callee) && /^\$(get|post|patch|delete)$/.test(callee.name.text)) {
    let node = callee.expression;
    const segments = [];
    while (ts.isPropertyAccessExpression(node) || ts.isElementAccessExpression(node)) {
      const part = ts.isPropertyAccessExpression(node) ? node.name.text : literal(node.argumentExpression);
      if (!part || part.includes("/")) return;
      segments.push(part);
      node = node.expression;
    }
    if (clients.has(declaration(node))) {
      return {method:callee.name.text.slice(1).toUpperCase(), path:"/" + segments.reverse().join("/")};
    }
  }
}

function jsxPage(node, declaration, imports, pages) {
  const attrs = new Map(node.attributes.properties.map(p => [p.name?.text,p.initializer]));
  if (attrs.has(undefined)) return;
  const path = literal(attrs.get("path"));
  if (path !== "/" && !valid(path)) return;
  const element = attrs.get("element")?.expression;
  const tag = element && ts.isJsxElement(element) ? element.openingElement.tagName :
    element && ts.isJsxSelfClosingElement(element) ? element.tagName : attrs.get("Component")?.expression;
  const file = imports.get(declaration(tag));
  if (file) pages.push({file, page:path});
}

function matching(routes, req) {
  if (!req || !valid(req.path) || !req.path.startsWith("/api/")) return;
  const parts = req.path.split("/");
  const hits = routes.filter(route => {
    if (route.method !== req.method) return false;
    const pattern = route.path.split("/");
    return pattern.length === parts.length &&
      pattern.every((p,i) => p.startsWith(":") || parts[i].startsWith(":") || p === parts[i]);
  });
  // A dynamic segment might also resolve to a literal route at runtime.
  if (hits.length === 1 && hits[0].path.split("/").every((p,i) => p.startsWith(":") || p === parts[i])) {
    return hits[0];
  }
}

// Recognize the narrow, static alias form also admitted by stack_config.
// Evaluating configuration during discovery would execute unapproved code.
function srcAlias(config) {
  if (!config) return false;
  const {sources, declaration} = parse({"vite.config.mjs":config});
  const stmt = sources.get("vite.config.mjs").statements.find(ts.isExportAssignment);
  let value = stmt?.expression;
  for (const name of ["resolve", "alias", "@"]) {
    if (!value || !ts.isObjectLiteralExpression(value) ||
        !value.properties.every(p => ts.isPropertyAssignment(p) && !ts.isComputedPropertyName(p.name))) return false;
    const props = value.properties.filter(p => p.name.text === name);
    if (props.length !== 1) return false;
    value = props[0].initializer;
  }
  return ts.isCallExpression(value) && imported(declaration(value.expression), "node:path", "resolve") &&
    value.arguments.length === 2 && value.arguments[0].getText() === "import.meta.dirname" &&
    literal(value.arguments[1]) === "src";
}

export function routeMap({files, api, vite, entry, config}) {
  const {sources, declaration} = parse(files);
  const routes = endpoints(sources.get(api), declaration);
  const prefix = posix.join(vite,"src") + "/";
  const modules = new Map([...sources].filter(([name]) => name !== api && name.startsWith(prefix)));
  const alias = srcAlias(config);
  const deps = new Map(), imports = new Map(), clients = new Set(), exports = new Map();
  for (const [file, src] of modules) {
    const links = new Set();
    deps.set(file, links);
    for (const stmt of src.statements) {
      if (ts.isVariableStatement(stmt)) {
        for (const d of stmt.declarationList.declarations) {
          if (!rpcClient(d, declaration)) continue;
          clients.add(d);
          if (modifier(stmt, ts.SyntaxKind.ExportKeyword)) exports.set(file+"#"+d.name.text, d);
        }
      }
      if (!ts.isImportDeclaration(stmt) || stmt.importClause?.isTypeOnly) continue;
      const target = stmt.moduleSpecifier.text;
      const dep = alias && target.startsWith("@/") ?
        resolve(prefix + "main.js", "./" + target.slice(2), modules) : resolve(file, target, modules);
      if (!dep) continue;
      const clause = stmt.importClause;
      if (clause?.name) imports.set(clause, dep);
      const named = clause?.namedBindings;
      if (!clause?.name && named && ts.isNamedImports(named) && named.elements.every(n => n.isTypeOnly)) continue;
      links.add(dep);
      if (named && ts.isNamedImports(named)) for (const symbol of named.elements) {
        if (!symbol.isTypeOnly) imports.set(symbol, dep);
      }
    }
  }
  for (const [local, file] of imports) {
    if (ts.isImportSpecifier(local) && exports.has(file+"#"+(local.propertyName ?? local.name).text)) clients.add(local);
  }
  const pages = [], calls = [];
  const reachable = new Set(entry ? [entry] : modules.keys());
  for (const file of reachable) {
    check(deps.has(file));
    for (const dep of deps.get(file)) reachable.add(dep);
  }
  let routed = false;
  for (const [file, src] of modules) {
    if (!reachable.has(file)) continue;
    walk(src, node => {
      if (ts.isJsxSelfClosingElement(node) || ts.isJsxOpeningElement(node)) {
        const tag = declaration(node.tagName);
        if (imported(tag, "react-router-dom", "Route") || imported(tag, "react-router", "Route")) {
          routed = true;
          jsxPage(node, declaration, imports, pages);
        }
      } else if (ts.isCallExpression(node)) {
        const route = matching(routes, request(node, declaration, clients));
        if (route) calls.push({file, route});
      }
    });
  }
  check(pages.length <= 128);
  // Prefer the conventional Vite entry when its imports resolve. With an
  // app-specific entry or alias the only evidence is the calling module itself.
  const main = [...modules.keys()].filter(name => /^main\.[jt]sx?$/.test(name.slice(prefix.length)));
  if (!routed && entry) pages.push({file:entry,page:"/"});
  else if (!routed && main.length === 1 && deps.get(main[0]).size) pages.push({file:main[0],page:"/"});
  const byFile = new Map([...modules.keys()].map(file => [file, new Set(routed || pages.length ? [] : ["/"])]));
  for (const {file,page} of pages) {
    const queue = new Set([file]);
    for (const next of queue) {
      byFile.get(next).add(page);
      for (const dep of deps.get(next)) queue.add(dep);
    }
  }
  for (const {file, route} of calls) {
    for (const page of byFile.get(file)) {
      if (!route.callers.some(c => c.page === page && c.file === file)) {
        check(route.callers.length < 16);
        route.callers.push({file, page});
      }
    }
  }
  return routes;
}

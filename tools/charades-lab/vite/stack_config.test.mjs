import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdirSync, mkdtempSync, realpathSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";

test("normalize only public constants, project src aliases and declared browser packages", t => {
  const cwd = realpathSync(mkdtempSync(join(tmpdir(), "test shop ")));
  t.after(() => rmSync(cwd, {recursive:true, force:true}));
  const src = join(cwd, "src");
  mkdirSync(src);
  writeFileSync(join(src, "edited.mjs"), "export default {}");
  const run = text => {
    writeFileSync(join(cwd, "vite.config.mjs"), text);
    return spawnSync(process.execPath, [join(import.meta.dirname, "stack_config.mjs")], {
      cwd, encoding:"utf8", input: JSON.stringify({deps:join(cwd, "node_modules"), packages:["clsx"]})
    });
  };
  const valid = run(`import {resolve} from 'node:path';
    console.log('Project diagnostics');
    export default {resolve:{alias:{'@':resolve('src')}}, define:{__LIMIT__:3, __SHOP__:JSON.stringify("南店")},
                    optimizeDeps:{include:["clsx"]}}`);
  assert.equal(valid.status, 0, valid.stderr);
  assert.deepEqual(JSON.parse(valid.stdout), {alias:[{find:"@",replacement:src}],
    define:{__LIMIT__:"3", __SHOP__:JSON.stringify("南店")}, include:["clsx"]});
  for (const text of [
    'export {default} from "./src/edited.mjs"', 'export default {plugins:[]}',
    'export default {server:{host:"0.0.0.0"}}', 'export default {envDir:"."}',
    'export default {resolve:{alias:{"@":process.cwd()}}}',
    'export default {define:{__BAD__:"process.env"}}', 'export default {define:{process:"true"}}',
    'export default {optimizeDeps:{include:["api"]}}', 'export default {optimizeDeps:{entries:["src"]}}'
  ]) assert.notEqual(run(text).status, 0, text);
});

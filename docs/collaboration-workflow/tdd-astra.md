# 协作流程 v2 · TDD

2026-12-29 事后补录，Astra。这里给出本次复核的方法，原始测试顺序未知。命令从仓库根目录执行，需已安装 PyYAML 的 Python 3。

## 来源和覆盖范围

```sh
git diff --shortstat d27ec50^1 d27ec50
git diff --exit-code d27ec50^2 d27ec50
git ls-tree -r --name-only d27ec50 -- docs
git show d27ec50:docs/01-requirements/project-spec-opus.md | grep -Ec '^### US-'
git show d27ec50:docs/01-requirements/project-spec-opus.md | grep -Ec '^- \*\*AC-'
git diff --exit-code d27ec50 70f5def -- tools/docs/check_docs.py docs/00-workflow .github/ISSUE_TEMPLATE .github/pull_request_template.md
```

W1、W5、W6 复核结果为相对第一父提交新增 18 个文件，与第二父提交内容相同。故事和验收条件分别为 6、13。末条命令无差异，检查器和指定流程文件可用同一口径复查。CI workflow 后续有扩展，未纳入该等价比较。

## 检查及反例

W2 至 W4 在本机用 `git show` 读取历史文件，在内存中替换检查器的文件读取和路径存在性判断，对原树的 10 个 Markdown 运行 [check_docs.py](../../tools/docs/check_docs.py) 的五组检查，全部通过。当前工作区用 `python3 -B tools/docs/check_docs.py` 检查已跟踪文件，结果对应当前版本。

W3 另在内存中删掉一个字段，确认会触发 `missing field risk-areas`。下面的复现命令不修改模板。

```sh
python3 -B - <<'PY'
import subprocess
import yaml
from tools.docs import check_docs as checks

name = ".github/ISSUE_TEMPLATE/3-work-ticket.yml"
form = yaml.safe_load(subprocess.check_output(["git", "show", "d27ec50:" + name]))
form["body"] = [item for item in form["body"] if item.get("id") != "risk-areas"]
errors = checks.check_form(name, form, *checks.ISSUE_FORMS[name])
assert errors == [name + ": missing field risk-areas"], errors
PY
```

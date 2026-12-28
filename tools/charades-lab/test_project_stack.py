"""Trusted local npm applications, dependency ownership and Git isolation. No network."""

import json
import tempfile
import unittest
from pathlib import Path

from project_git import Project, fingerprint, git
from project_vite import configure
from provider import LabError


class StackTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo, self.tasks = home / "source", home / "tasks"
        self.app = self.repo / "apps/shop"
        self.src = "apps/shop/src/view.jsx"
        self.api = "apps/shop/api/index.mjs"
        self.deps = self.app / "node_modules"
        self.module = self.deps / "@local/ui"
        self.module.mkdir(parents=True)
        (self.app / "api").mkdir()
        (self.app / "src").mkdir()
        (self.repo / ".gitignore").write_text("node_modules/\n")
        (self.repo / self.src).write_text("export default 1\n")
        (self.app / "index.html").write_text('<script type="module" src="/src/view.jsx"></script>')
        for name in ("vite.config.mjs", "api/index.mjs"):
            (self.app / name).write_text('throw Error("not during setup")')
        self.manifest = {"dependencies": {"@local/ui": "^1.2.3"}}
        self.lock = {
            "lockfileVersion": 3,
            "packages": {"": self.manifest, "node_modules/@local/ui": {"version": "1.3.0"}},
        }
        (self.module / "package.json").write_text(json.dumps({"name": "@local/ui", "version": "1.3.0"}))
        git(self.repo, "init", "--template=", "-b", "main")
        self.seed()

    def seed(self):
        for name, value in (("package.json", self.manifest), ("package-lock.json", self.lock)):
            (self.app / name).write_text(json.dumps(value))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "test: local stack project-astra")

    def project(self, *, joint=False):
        project = Project(self.repo, self.tasks, dynamic=True)
        configure(project, "apps/shop", stack=True, api_entry=self.api if joint else "")
        return project

    def start(self):
        task = self.project().task(self.src)
        task.start()
        return task

    def test_approval_layout_repeated_link_and_commit(self):
        project = self.project()
        self.assertEqual(project.stack.packages, ["@local/ui"])
        self.assertEqual(project.stack.deps, self.deps)
        task = project.task(self.src)
        self.assertFalse(self.tasks.exists())
        task.start()
        parent = task.path.parent
        self.assertEqual((parent.parent, task.path.name), (self.tasks, "repo"))
        self.assertEqual(parent.stat().st_mode & 0o777, 0o700)
        link = parent / "node_modules"
        self.assertFalse(link.is_symlink())
        task.unlink_stack()
        task.link_stack()
        before = fingerprint(link)
        self.assertEqual(link.readlink(), self.deps)
        task.apply("export default 2\n")
        task.link_stack()
        self.assertEqual(fingerprint(link), before)
        for action in (task.commit, task.discard):
            with self.assertRaises(LabError):
                action()
        task.unlink_stack()
        task.unlink_stack()
        self.assertEqual(list(parent.iterdir()), [task.path])
        head = task.commit()
        self.assertEqual(
            git(self.repo, "diff", "--name-only", project.base, head), (self.src + "\n").encode()
        )
        self.assertEqual(git(self.repo, "status", "--porcelain"), b"")
        self.assertTrue(self.module.is_dir())

    def test_link_then_discard_removes_only_private_parent(self):
        task = self.start()
        task.link_stack()
        task.unlink_stack()
        task.discard()
        self.assertEqual(list(self.tasks.iterdir()), [])
        self.assertTrue(self.module.is_dir())

    def test_bad_lock_or_unsupported_spec_before_worktree(self):
        self.lock["lockfileVersion"] = 2
        self.seed()
        with self.assertRaises(LabError):
            self.project()
        self.lock["lockfileVersion"] = 3
        for spec in ("~1.2.2", "^2.0.0", "file:../../pkg", "workspace:*", "npm:other@1.3.0"):
            self.manifest["dependencies"]["@local/ui"] = spec
            self.seed()
            with self.subTest(spec=spec), self.assertRaises(LabError):
                self.project()
        self.assertFalse(self.tasks.exists())

    def test_root_spec_must_match_and_direct_dependencies_must_be_installed(self):
        self.lock["packages"][""] = {"dependencies": {"@local/ui": "1.3.0"}}
        self.seed()
        with self.assertRaises(LabError):
            self.project()
        self.lock["packages"][""] = self.manifest
        self.seed()
        for values in (
            {},
            {"name": "@local/ui", "version": "1.3.1"},
            {"name": "wrong", "version": "1.3.0"},
        ):
            (self.module / "package.json").write_text(json.dumps(values))
            with self.assertRaises(LabError):
                self.project()
        (self.module / "package.json").unlink()
        with self.assertRaises(LabError):
            self.project()

    def test_ignored_or_untracked_api_is_not_an_entry(self):
        git(self.repo, "rm", "--cached", "apps/shop/api/index.mjs")
        (self.repo / ".gitignore").write_text("node_modules/\napi/\n")
        self.seed()
        with self.assertRaises(LabError):
            self.project()

    def test_entry_content_at_checkout_must_match_tracked_blob(self):
        # A branch attribute can change the checked-out bytes despite a clean Git status.
        (self.repo / ".gitattributes").write_text("*.mjs text eol=crlf\n")
        (self.app / "vite.config.mjs").write_bytes(b"export default {}\r\n")
        self.seed()
        self.assertEqual(git(self.repo, "status", "--porcelain"), b"")
        with self.assertRaises(LabError):
            self.project()

    def test_symlinked_dependency_root_and_direct_package_rejected(self):
        for path in (self.deps, self.module):
            other = path.with_name("other")
            path.rename(other)
            path.symlink_to(other)
            with self.assertRaises(LabError):
                self.project()
            path.unlink()
            other.rename(path)

    def test_reinstalled_directory_or_manifest_blocks_next_round(self):
        for path in (self.module, self.module / "package.json"):
            task = self.start()
            task.link_stack()
            saved = path.with_name("saved")
            path.rename(saved)
            if saved.is_dir():
                path.mkdir()
                (path / "package.json").write_bytes((saved / "package.json").read_bytes())
            else:
                path.write_bytes(saved.read_bytes())
            with self.assertRaises(LabError):
                task.link_stack()
            self.assertFalse(task.can_discard)

    def test_changed_config_blocks_link_before_execution(self):
        task = self.start()
        config = task.path / "apps/shop/vite.config.mjs"
        config.write_text("export default {}")
        with self.assertRaises(LabError):
            task.link_stack()
        self.assertFalse(task.can_discard)
        self.assertFalse((task.path.parent / "node_modules").is_symlink())

    def test_foreign_link_even_to_same_target_is_preserved(self):
        task = self.start()
        task.link_stack()
        link = task.path.parent / "node_modules"
        moved = self.tasks / "original"
        link.rename(moved)
        link.symlink_to(self.deps)
        with self.assertRaises(LabError):
            task.unlink_stack()
        self.assertFalse(task.can_discard)
        self.assertTrue(link.is_symlink())
        with self.assertRaises(LabError):
            task.discard()

    def test_existing_sibling_is_not_overwritten(self):
        task = self.start()
        foreign = task.path.parent / "node_modules"
        foreign.write_text("keep")
        with self.assertRaises(LabError):
            task.link_stack()
        self.assertFalse(task.can_discard)
        self.assertEqual(foreign.read_text(), "keep")

    def test_sibling_or_parent_replacement_prevents_discard(self):
        task = self.start()
        (task.path.parent / "artifact").touch()
        with self.assertRaises(LabError):
            task.discard()
        self.assertTrue(task.path.exists())
        task = self.start()
        parent = task.path.parent
        moved = self.tasks / "moved"
        parent.rename(moved)
        parent.mkdir(mode=0o700)
        (moved / "repo").rename(task.path)
        with self.assertRaises(LabError):
            task.discard()
        self.assertTrue(task.path.exists())

    def test_joint_scope_is_explicit_and_source_and_task_use_distinct_api_bytes(self):
        plain = self.project()
        with self.assertRaises(LabError):
            plain.task([self.src, self.api])
        project = self.project(joint=True)
        for files in ([self.src], [self.api]):
            with self.assertRaises(LabError):
                project.task(files)
        self.assertFalse(self.tasks.exists())
        task = project.task([self.src, self.api])
        original = task.start()
        task.link_stack()
        api = "export default () => Response.json({count: 1})\n"
        edits = {self.api: api, self.src: "export default 2\n"}
        task.apply(edits)
        self.assertEqual(task.current(), edits)
        self.assertEqual((self.repo / self.api).read_text(), original[self.api])
        task.link_stack()
        task.apply({self.api: api.replace("1", "2")})
        task.unlink_stack()
        diff = task.preview
        head = task.commit()
        self.assertEqual(git(self.repo, "diff", project.base, head), diff.encode())
        project.check()

    def test_task_rejects_api_or_manifest_tampering_after_publication(self):
        for path in (self.api, "apps/shop/package.json"):
            task = self.project(joint=True).task([self.api, self.src])
            task.start()
            task.link_stack()
            task.apply({self.api: "export default 1\n"})
            (task.path / path).write_text("foreign")
            with self.assertRaises(LabError):
                task.unlink_stack()
            self.assertIsNotNone(task.link)
            self.assertFalse(task.can_discard)

    def test_source_cannot_follow_the_approved_task_api(self):
        task = self.project(joint=True).task([self.api, self.src])
        task.start()
        task.apply({self.api: "export default 2\n"})
        (self.repo / self.api).write_text("export default 2\n")
        with self.assertRaises(LabError):
            task.project.stack.verify(self.repo)
        with self.assertRaises(LabError):
            task.commit()
        self.assertFalse(task.can_discard)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo, self.tasks = home / "source", home / "tasks"
        self.src, self.api = "web/src/view.tsx", "service/src/index.ts"
        self.deps = self.repo / "node_modules"
        self.nested = self.repo / "service/node_modules"
        self.deps.mkdir(parents=True)
        for folder in ("service", "web"):
            (self.repo / folder / "src").mkdir(parents=True)
            (self.deps / folder).symlink_to(self.repo / folder)
        (self.repo / ".gitignore").write_text("node_modules/\n")
        (self.repo / "web/index.html").write_text('<script type="module" src="/src/view.tsx"></script>')
        (self.repo / self.src).write_text("export default 1\n")
        (self.repo / self.api).write_text("export default () => Response.json({ok:true})\n")
        self.manifests = {
            "": {"workspaces": ["service", "web"], "devDependencies": {"runner": "^2.0.0"}},
            "service": {"name": "service", "dependencies": {"zod": "^4.0.0"}},
            "web": {"name": "web", "dependencies": {"react": "^19.0.0"}},
        }
        self.packages = {key: dict(value) for key, value in self.manifests.items()}
        for name in ("service", "web"):
            self.packages["node_modules/" + name] = {"resolved": name, "link": True}
        for base, name, version in (
            (self.deps, "runner", "2.1.0"),
            (self.deps, "react", "19.2.0"),
            (self.nested, "zod", "4.6.7"),
        ):
            folder = base / name
            folder.mkdir(parents=True)
            self.packages[folder.relative_to(self.repo).as_posix()] = {"version": version}
            (folder / "package.json").write_text(json.dumps({"name": name, "version": version}))
        git(self.repo, "init", "--template=", "-b", "main")
        self.seed()

    def seed(self):
        for directory, manifest in self.manifests.items():
            (self.repo / directory / "package.json").write_text(json.dumps(manifest))
        lock = {"lockfileVersion": 3, "packages": self.packages}
        (self.repo / "package-lock.json").write_text(json.dumps(lock))
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "test: workspace-astra")

    def project(self, entry=None):
        project = Project(self.repo, self.tasks, dynamic=True)
        configure(project, "web", stack=True, api_entry=self.api if entry is None else entry)
        return project

    def test_two_workspaces_no_vite_config_and_no_git_dependency_changes(self):
        project = self.project()
        self.assertEqual(project.stack.nested_deps, self.nested)
        self.assertTrue(project.stack.workspace)
        self.assertEqual(set(project.stack.packages), {"runner", "react", "zod"})
        self.assertNotIn("web/vite.config.mjs", project.stack.entries)
        task = project.task([self.src, self.api])
        task.start()
        task.link_stack()
        self.assertEqual((task.path.parent / "node_modules").readlink(), self.deps)
        task.apply({self.api: "export default () => Response.json({ok:false})\n"})
        task.unlink_stack()
        task.discard()
        self.assertEqual(list(self.tasks.iterdir()), [])
        project.check()
        self.assertTrue((self.nested / "zod/package.json").is_file())

    def test_bad_workspace_or_api_path_is_rejected(self):
        for name in (
            "",
            "web/src/index.ts",
            "service/../service/src/index.ts",
            "/service/src/index.js",
            "service/src/app.ts",
        ):
            with self.subTest(name=name), self.assertRaises(LabError):
                self.project(name)
        self.manifests[""]["workspaces"] = ["service", "web", "extra"]
        self.seed()
        with self.assertRaises(LabError):
            self.project()

    def test_each_workspace_and_root_must_match_lock_and_install(self):
        for key in ("node_modules/react", "node_modules/runner", "service/node_modules/zod"):
            original = self.packages[key]
            self.packages[key] = {"version": "1.0.0"}
            self.seed()
            with self.subTest(key=key), self.assertRaises(LabError):
                self.project()
            self.packages[key] = original
        self.manifests["service"]["dependencies"] = {"zod": "~4.6.7"}
        self.seed()
        with self.assertRaises(LabError):
            self.project()
        self.assertFalse(self.tasks.exists())

    def test_nested_package_replacement_and_symlink(self):
        project = self.project()
        path = self.nested / "zod/package.json"
        path.write_text('{"name":"zod","version":"4.5.0"}')
        with self.assertRaises(LabError):
            project.check()
        with self.assertRaises(LabError):
            self.project()
        path.write_text('{"name":"zod","version":"4.6.7"}')
        other = self.tasks / "nested"
        self.tasks.mkdir()
        self.nested.rename(other)
        self.nested.symlink_to(other)
        with self.assertRaises(LabError):
            self.project()

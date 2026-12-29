"""Local npm discovery never starts application code or creates a task."""

import json
import tempfile
import unittest
from pathlib import Path

from project_git import Project, git
from project_vite import configure
from provider import LabError
from stack_start import configure_discovered


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.repo, self.tasks = home / "repo", home / "tasks"
        self.repo.mkdir()
        git(self.repo, "init", "--template=", "-b", "main")
        self.front = {
            "name": "ui",
            "scripts": {"dev": "vite"},
            "dependencies": dict.fromkeys(("react", "react-dom", "vite"), "1.0.0"),
        }
        self.back = {
            "name": "svc",
            "scripts": {"dev": "wrangler dev"},
            "dependencies": {"hono": "^1.0.0", "wrangler": "1.0.0", "tsx": "1.0.0"},
            "exports": {".": {"types": "./src/api.ts", "default": "./src/api.ts"}},
        }
        self.root = {"workspaces": ["svc", "ui"], "scripts": {"dev": "touch SHOULD_NOT_EXIST"}}
        self.manifests = {"": self.root, "ui": self.front, "svc": self.back}
        self.write(".gitignore", "node_modules/")
        self.write("ui/index.html", '<script type="module" src="/src/main.jsx"></script>')
        self.write("ui/src/main.jsx", "export default 1")
        self.write("svc/wrangler.toml", 'main = "src/api.ts"')
        self.write("svc/src/api.ts", "throw Error('never during admission')")

    def write(self, name, data):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data if isinstance(data, str) else json.dumps(data))

    def project(self):
        packages = {}
        for directory, manifest in self.manifests.items():
            self.write(Path(directory) / "package.json", manifest)
            packages[directory] = manifest
            for name in manifest.get("dependencies", {}):
                key = "node_modules/" + name
                packages[key] = {"version": "1.0.0"}
                self.write(key + "/package.json", {"name": name, "version": "1.0.0"})
        self.write("package-lock.json", {"lockfileVersion": 3, "packages": packages})
        git(self.repo, "add", ".")
        git(self.repo, "commit", "--allow-empty", "-m", "test: fixture-astra")
        return Project(self.repo, self.tasks, dynamic=True)

    def test_worker_and_manual_mode_are_separate(self):
        for names in (["ui", "svc"], ["svc", "ui"]):
            self.root["workspaces"] = names
            project = self.project()
            msg = configure_discovered(project)
            self.assertIn("Wrangler", msg)
            self.assertIn("Vite", msg)
            self.assertNotIn("touch", msg)
            self.assertEqual((project.vite, project.stack.api_entry), ("ui", "svc/src/api.ts"))
            self.assertFalse(self.tasks.exists())
            self.assertFalse((self.repo / "SHOULD_NOT_EXIST").exists())
            with self.assertRaises(LabError):
                manual = Project(self.repo, self.tasks, dynamic=True)
                configure(manual, "ui", stack=True, api_entry="svc/src/api.ts")
        task = project.task(["ui/src/main.jsx", "svc/src/api.ts"])
        task.start()
        (task.path / "svc/wrangler.toml").write_text('main = "src/other.ts"')
        with self.assertRaises(LabError):
            task.link_stack()

    def test_independent_sources_of_startup_evidence(self):
        (self.repo / "svc/wrangler.toml").unlink()
        self.back.pop("exports")
        for script in ("node ./src/api.ts", "tsx watch src/api.ts"):
            self.back["scripts"]["dev"] = script
            project = self.project()
            configure_discovered(project)
            self.assertEqual(project.stack.api_entry, "svc/src/api.ts")
        self.back.pop("scripts")
        self.back["main"] = "./src/api.ts"
        configure_discovered(self.project())

    def test_conflicts_or_unknown_entries_are_not_guessed(self):
        self.write("svc/src/other.ts", "export default 2")
        for value in (
            "src/other.ts",
            "../ui/src/main.ts",
            "/src/api.ts",
            "src/foo/../api.ts",
            "src/*.ts",
            "src/api.d.ts",
            None,
            [],
        ):
            self.back["main"] = value
            with self.subTest(value=value), self.assertRaises(LabError):
                configure_discovered(self.project())
        self.back.pop("main")
        self.back["scripts"]["dev"] = "node src/api.ts && touch SHOULD_NOT_EXIST"
        with self.assertRaises(LabError):
            configure_discovered(self.project())
        self.assertFalse((self.repo / "SHOULD_NOT_EXIST").exists())

    def test_unsupported_or_competing_wrangler_config_is_not_ignored(self):
        self.write("svc/wrangler.jsonc", '{"main":"src/other.ts"}')
        with self.assertRaises(LabError):
            configure_discovered(self.project())
        (self.repo / "svc/wrangler.jsonc").unlink()
        self.write("svc/wrangler.toml", 'main = "src/other.ts"\nmain = "src/api.ts"')
        with self.assertRaises(LabError):
            configure_discovered(self.project())

    def test_dirty_tree_symlink_missing_package_and_malformed_workspace(self):
        project = self.project()
        self.write("dirty.txt", "changed")
        with self.assertRaises(LabError):
            configure_discovered(project)
        project = self.project()
        (self.repo / "node_modules/vite/package.json").unlink()
        with self.assertRaises(LabError):
            configure_discovered(project)
        (self.repo / "link").symlink_to("ui")
        with self.assertRaises(LabError):
            configure_discovered(self.project())
        (self.repo / "link").unlink()
        for values in (["ui", "ui"], ["ui", "../svc"], [[], "ui"], "ui", None):
            self.root["workspaces"] = values
            with self.subTest(values=values), self.assertRaises(LabError):
                configure_discovered(self.project())

    def test_single_package_dev_script_is_only_a_hint(self):
        self.front["dependencies"].update(self.back["dependencies"])
        self.front["scripts"]["dev"] = "node dev.mjs"
        self.manifests = {"": self.front}
        self.write("dev.mjs", "throw Error('must not run')")
        self.write("index.html", "<main></main>")
        self.write("src/main.jsx", "export default 1")
        self.write("api/index.mjs", "throw Error('must not run')")
        self.write("vite.config.mjs", "throw Error('must not run')")
        project = self.project()
        self.assertIn("dev.mjs", configure_discovered(project))
        self.assertEqual(project.stack.api_entry, "api/index.mjs")
        self.assertEqual(project.vite, ".")
        self.assertFalse(self.tasks.exists())

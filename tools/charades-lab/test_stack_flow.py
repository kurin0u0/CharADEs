"""Integrate the stack worker with publication, service loss and recovery."""

import http.client
import json
import shutil
import threading
import time
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

import project_vite
import test_project_stack
from project import ProjectLab
from project_git import Project
from project_vite import Vite, configure
from provider import LabError

ORIGIN = "http://127.0.0.1:43125"


class StackFlowTests(unittest.TestCase):
    def setUp(self):
        fixture = test_project_stack.StackTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.fixture = fixture
        (fixture.app / "vite.config.mjs").write_text(
            'console.log("project config"); export default {define:{__VALUE__:1}}'
        )
        (fixture.app / "api/index.mjs").write_text(
            """console.log("project API")
            export default async req => {
              if (new URL(req.url).pathname === "/api/stop") process.exit(1)
              return Response.json({ok:true})
            }"""
        )
        fixture.seed()
        self.project = Project(fixture.repo, fixture.tasks, dynamic=True)
        configure(self.project, "apps/shop", stack=True)
        self.enterContext(patch("project_vite.shutil.which", return_value=shutil.which("node")))

    def test_two_publications_one_config_no_backend_or_arbitrary_imports_in_client(self):
        task = self.project.task(self.fixture.src)
        task.start()
        runtime = Vite(task, ORIGIN)
        self.addCleanup(runtime.close)
        cancel = threading.Event()

        def publish(text):
            task.apply(text, publish=runtime.publish)

        with patch("project_vite.run_cli", wraps=project_vite.run_cli) as calls:
            first = "document.title=String(__VALUE__)"
            runtime.prepare({task.file: first}, cancel)
            publish(first)
            before = runtime.url
            for source in (
                'import "../api/index.mjs"',
                'import "@local/ui"',
                'import "../../node_modules/@local/ui"',
                'import "/src/../api/index.mjs"',
            ):
                with self.assertRaises(LabError):
                    runtime.prepare({task.file: source}, cancel)
                self.assertEqual(task.current(), first)
                self.assertEqual(runtime.url, before)
            second = "document.title=String(__VALUE__+1)"
            runtime.prepare({task.file: second}, cancel)
            publish(second)
            self.assertEqual(runtime.url, before)
            self.assertEqual(
                sum(a.args[0][-1].endswith("stack_config.mjs") for a in calls.call_args_list), 1
            )
        runtime.close()
        self.assertEqual(task.current(), second)
        task.discard()

    def test_dead_worker_revokes_commit_and_cleans_link_before_discard(self):
        lab = ProjectLab(self.project)
        self.addCleanup(lab.close)
        lab.origin = ORIGIN
        spec = {
            "goal": "标题",
            "behavior": "更新",
            "non_goals": "无",
            "acceptance": "生效",
            "question": "",
        }
        edit = {"edits": [{"old": "export default 1", "new": "document.title='ok'"}]}
        with patch("project_model.query", side_effect=[(spec, None), (edit, None)]):

            def act(action, **extra):
                return lab.action({"action": action, "revision": lab.revision, **extra})

            act("select", file=self.fixture.src)
            rev = act("listen")["revision"]
            lab.recognize(rev, b"00", lambda _: "更新")
            act("draft")
            lab.worker.join(5)
            self.assertFalse(self.fixture.tasks.exists())
            act("approve")
            lab.worker.join(15)
        state = lab.state()
        self.assertEqual(state["phase"], "PREVIEW_ALIGN", state["error"])
        url = urlsplit(state["dev_url"])
        conn = http.client.HTTPConnection(url.netloc, timeout=4)
        self.addCleanup(conn.close)
        conn.request("GET", url.path + "api/ok")
        self.assertEqual(json.loads(conn.getresponse().read()), {"ok": True})
        with self.assertRaises((ConnectionError, http.client.RemoteDisconnected)):
            conn.request("GET", url.path + "api/stop")
            conn.getresponse()
        end = time.monotonic() + 5
        while time.monotonic() < end and lab.state()["phase"] != "FAILED":
            time.sleep(0.04)
        self.assertEqual(lab.state()["actions"], ["discard"])
        with self.assertRaises(LabError):
            lab.action({"action": "commit", "revision": state["revision"]})
        self.assertIsNone(lab.task.link)
        act("discard")
        self.assertEqual(list(self.fixture.tasks.iterdir()), [])

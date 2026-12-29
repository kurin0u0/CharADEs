"""Git, TypeScript parser, spoken targets and the one-way status channel."""

import contextlib
import io
import os
import shutil
import threading
import unittest
from unittest.mock import patch

import test_stack_start
from locator import Location, locate
from project import ProjectLab
from project_server import main
from provider import LabError
from route_observer import RECORD, RouteObserver
from stack_discovery import discover, validate_routes

BACK = """
import {Hono} from 'hono'
const app = new Hono().get('/api/jobs', list).post('/api/jobs', add)
export default app
"""
READ = "ui/src/Queue.tsx"
WRITE = "ui/src/Checkout.jsx"
API = "svc/src/api.ts"


class MappingTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch("project_vite.shutil.which", return_value=shutil.which("node"))
        )
        f = self.f = test_stack_start.DiscoveryTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        f.write(API, BACK)
        f.write(
            "ui/src/main.jsx",
            """
import { Route } from "react-router-dom"
import List from "./Queue"
import Add from "./Checkout"
export default () => <><Route path="/inbox" element={<List/>}/><Route path="/new" element={<Add/>}/></>
""",
        )
        f.write(READ, "export default () => fetch('/api/jobs')")
        f.write(WRITE, "export default () => fetch('/api/jobs', {method:'POST'})")
        self.project = f.project()

    def target(self, text, selection=None):
        return locate(
            self.project, API, selection or Location(), [text], threading.Event()
        )[0]

    def test_page_and_spoken_method_disambiguate_the_same_endpoint(self):
        discover(self.project)
        lab = ProjectLab(self.project)
        self.addCleanup(lab.close)
        view = lab.state()["discovery"]
        self.assertEqual(view["observed"], [])
        self.assertNotIn("SHOULD_NOT_EXIST", view["startup"])
        self.assertNotIn("fetch(", str(view))
        for text, path in [
            ("检查 /inbox 页面", READ),
            ("修改 POST /api/jobs", WRITE),
            ("调整 GET jobs 接口", READ),
        ]:
            picked = self.target(text)
            self.assertEqual([file for file, _ in picked.reasons], [path, API])
            self.assertIn("识别", picked.reasons[-1][1])
        choices = self.target("检查 /api/jobs 请求")
        self.assertEqual({name for name, _ in choices.candidates}, {READ, WRITE})
        self.assertEqual(
            self.target("选第二个", choices).reasons[0], choices.candidates[1]
        )
        self.assertFalse(self.f.tasks.exists())

    def test_unproven_link_and_invalid_syntax_both_stop_before_admission(self):
        for src in [BACK.replace("/api/jobs", "/api/other"), "export default ("]:
            self.f.write(API, src)
            project = self.f.project()
            with self.assertRaises(LabError):
                discover(project)
            self.assertFalse(hasattr(project, "discovery"))
            self.assertFalse(self.f.tasks.exists())

    def test_cli_modes_and_openai_are_mutually_exclusive(self):
        for flags in [
            ["--stack", "."],
            ["--edit-api", API],
            ["--vite", "ui"],
            ["--realtime", "openai"],
        ]:
            with (
                self.subTest(flags=flags),
                patch("project_server._provider") as provider,
            ):
                with (
                    self.assertRaises(SystemExit),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    main(["--discover-stack", *flags])
                provider.assert_not_called()


class EvidenceTests(unittest.TestCase):
    def test_unsafe_or_external_fields_cannot_be_published(self):
        row = {
            "path": "/api/jobs",
            "method": "GET",
            "callers": [{"file": READ, "page": "/"}],
        }
        validate_routes([row], {READ})
        for invalid in [
            {"path": "/api/a?x=1"},
            {"method": "PUT"},
            {"callers": []},
            {"callers": [{"file": API, "page": "/"}]},
            {"data": "do not keep"},
            {"callers": [{"file": READ, "page": "https://x"}]},
        ]:
            with self.assertRaises(LabError):
                validate_routes([row | invalid], {READ})
        with self.assertRaises(LabError):
            validate_routes([row, row], {READ})

    def test_old_or_malformed_observations_never_advance_the_preview(self):
        obs = RouteObserver([{"path": "/api/items/:id", "method": "GET"}])
        self.addCleanup(obs.close)
        payload = {}
        with obs.channel(payload) as (fd,):
            obs.published()
            os.write(fd, RECORD.pack(1, 0, 201))
            self.assertEqual(obs.snapshot(), [{"route": 0, "status": 201}])
            obs.published()
            os.write(
                fd,
                RECORD.pack(1, 0, 200)
                + RECORD.pack(2, 1, 200)
                + RECORD.pack(2, 0, 999),
            )
            self.assertEqual(obs.snapshot(), [])
            os.write(fd, RECORD.pack(2, 0, 200) + RECORD.pack(2, 0, 409))
            self.assertEqual(obs.snapshot(), [{"route": 0, "status": 409}])
            self.assertEqual(obs.snapshot(), [{"route": 0, "status": 409}])
            os.write(fd, b"bad")
            self.assertEqual(obs.snapshot(), [])
        self.assertEqual(obs.snapshot(), [])
        self.assertEqual(obs.generation, 2)

"""A only. Real loopback and temporary Git. No device, browser grant or real model."""

import unittest
from functools import cached_property
from unittest.mock import patch

from delta_cases import BLUE
from delta_fixture import API, JSX, card, form
from delta_media import evidence
from preview_recall import encode_png
from test_preview_delta import setup


# The successful and context-only bases differ solely in the old length alert.
CONTEXT = form(20).replace("任务名称已存在", "名称重复")
BASE = CONTEXT.replace("任务名称过长", "名称超限")
MISSING = form().replace("任务名称过长", "名称超限")
PCM = bytes(range(160)) * 4
GATES = ("prepare", "open", "proposing", "returning", "adopting")
CHECKS = (*GATES[:2], "before_decode", "decoded", "recognized", *GATES[2:])


class ContextHttpTests(unittest.TestCase):
    @cached_property
    def image(self):
        # Prepare-only controls stay independent of macOS fonts and Pillow.
        return evidence("length")

    def calls(self, lab, fake, count):
        self.assertEqual(lab.provider.calls, ["SPEC_DRAFTING", "EXECUTING"])
        self.assertEqual(fake.calls, [len(PCM)] * count)
        self.assertEqual(len(fake.seen), count)
        if count:
            self.assertEqual(fake.seen[0]["image"], encode_png(self.image[1]))

    def identify(self, client, fake):
        with patch.object(client.server.delta, "decode", wraps=fake.decode) as decode:
            out = client.turn(*self.image, PCM)
            decode.assert_called_once_with(PCM)
        self.assertEqual((out["heard"], out["target"], out["color"]), (BLUE, "length", "deep_blue"))
        self.calls(client.server.lab, fake, 1)
        return out

    def test_j2_same_final_source_both_alerts_added(self):
        with setup(baseline=BASE) as (client, fake, _):
            lab = client.server.lab
            self.single_file(lab)
            self.assertTrue(any(line.startswith("+") and "任务名称过长" in line
                                for line in lab.diff.splitlines()))
            client.open()
            draft = client.target(self.identify(client, fake))
            self.assertEqual(draft["kind"], "draft")
            self.assertEqual(client.adopt(draft)["phase"], "AWAITING_APPROVAL")
            self.calls(lab, fake, 1)

    def single_file(self, lab):
        self.assertEqual(lab.selected, [JSX, API])
        self.assertEqual((lab.task.path / JSX).read_bytes(), form().encode())
        headers = [line for line in lab.diff.splitlines() if line.startswith("diff --git ")]
        self.assertEqual(headers, [f"diff --git a/{JSX} b/{JSX}"])

    def unsupported(self, options):
        with setup(**options) as (client, fake, _):
            lab = client.server.lab
            before = client.state()
            if options.get("baseline") == CONTEXT and "source" not in options:
                self.single_file(lab)
                rows = [line for line in lab.diff.splitlines() if "任务名称过长" in line]
                self.assertEqual([row[0] for row in rows], [" "])
            if options.get("api_change"):
                self.assertIn(f"diff --git a/{API} b/{API}", lab.diff)
            with patch.object(lab, "action", wraps=lab.action) as action:
                reply = client.request("prepare", {"revision": before["revision"]})
                self.assertEqual(reply[0], 409)
                self.assertEqual(reply[1], {"error": "当前项目不符合预览反馈范围"})
                action.assert_not_called()
            self.assertIsNone(client.server.delta.current)
            self.assertEqual(client.state(), before)
            self.assertTrue(lab.task.can_discard)
            self.assertFalse(lab.keep)
            self.calls(lab, fake, 0)
            return lab.diff

    def matrix(self, **options):
        # Capture a *real* alternate cumulative patch. Later faults are controlled
        # contradictions of a verified publication, never an alternate way to create it.
        other_diff = self.unsupported(options)
        for gate in GATES[1:]:
            with self.subTest(gate=gate), setup(baseline=BASE) as (client, fake, _):
                lab = client.server.lab
                visited = []
                old = client.state()

                def inject(stage):
                    visited.append(stage)
                    if stage != gate:
                        return
                    if "applied" in options:
                        # Even an in-place change to the shared spec/applied object must fail.
                        lab.applied.update(options["applied"])
                    elif "source" in options:
                        (lab.task.path / JSX).write_bytes(options["source"].encode())
                    else:
                        lab.task.preview = other_diff

                client.server.delta.observe = inject
                with patch.object(lab, "action", wraps=lab.action) as action:
                    client.prepare()
                    client.mounted()
                    self.calls(lab, fake, 0)
                    if gate == "open":
                        reply = client.post("open", mount=client.mount)
                    else:
                        client.activate()
                        out = self.identify(client, fake)
                        if gate == "adopting":
                            draft = client.target(out)
                            self.assertIn("adopt_delta", client.state()["actions"])
                            reply = client.publish(draft)
                        else:
                            reply = client.post("target", target_ref=out["target_ref"])
                    action.assert_not_called()
                code, data = reply
                self.assertEqual((code, set(data)), (409, {"error"}))
                self.assertEqual(visited, list(CHECKS[:CHECKS.index(gate) + 1]))
                state = client.state()
                self.assertEqual((state["phase"], state["actions"], state["dev_url"]), ("FAILED", [], ""))
                self.assertTrue(lab.keep and lab.task.path.is_dir())
                self.assertFalse(lab.task.can_discard)
                self.assertIsNone(client.server.delta.current)
                self.assertEqual(state["revision"], old["revision"] + 1)
                self.assertEqual(state["spec"], options.get("applied", old["spec"]))
                for key in ("base", "branch", "selected", "iteration", "diff"):
                    self.assertEqual(state[key], old[key])
                self.assertEqual(client.post("live")[0], 409)
                self.assertEqual(client.request("prepare", {"revision": state["revision"]})[0], 409)
                self.assertEqual(client.state(), state)
                self.calls(lab, fake, int(gate != "open"))

    def test_j2_context(self):
        self.matrix(baseline=CONTEXT)

    def test_j2_deletion(self):
        self.matrix(baseline=CONTEXT, source=MISSING)

    def test_j2_comment(self):
        self.matrix(source=MISSING + "// 任务名称过长\n")

    def test_j2_duplicate(self):
        self.matrix(source=form() + 'const label = "任务名称过长";\n')

    def test_j3_applied_limit(self):
        self.matrix(baseline=BASE, applied=card(20))

    def test_j3_applied_preservation(self):
        self.matrix(baseline=BASE, applied=dict(card(), non_goals="仅保留另一条提示。"))

    def test_j3_source_limit(self):
        self.matrix(baseline=BASE, source=form(20))

    def test_prior_api_change_is_unsupported_not_frozen(self):
        self.unsupported(dict(baseline=BASE, api_change=True))

    def test_prepare_requires_a_directly_mounted_form(self):
        src = form()
        prefix, mount = src.rstrip().rsplit("\n", 1)
        alias = src.replace("{createRoot}", "{createRoot as root}").replace("createRoot(", "root(")
        for reason, altered in {
            "no root": prefix,
            "welcome": src.replace("<Form/>", "<p>欢迎</p>"),
            "unused alerts": prefix.replace("function Form(", "function Unused(")
                             + "\nfunction Form() { return null; }\n" + mount,
            "early return": src.replace("return <form", "return null; return <form"),
            "second root": src + mount,
            "alias": alias,
            "dynamic": src.replace("<Form/>", "false ? <Form/> : null"),
            "wrong root": src.replace('"root"', '"another"'),
            "wrong import": src.replace('"react-dom/client"', '"other/client"'),
            "missing state": src.replace('useState("")', '["", () => {}]'),
            "unbound submit": src.replace("onSubmit={submit}", "onSubmit={() => {}}"),
            "dead handler": src.replace("event.preventDefault();", "return; event.preventDefault();"),
            "hidden": src.replace("<form ", "<form hidden "),
        }.items():
            with self.subTest(reason=reason):
                self.assertNotEqual(src, altered)
                self.unsupported(dict(source=altered))

    def test_prepare_direct_form_control(self):
        for limit in (10, 20):
            source = form(limit).replace("<Form/>", "<Form />").replace('"root"', "'root'")
            with self.subTest(limit=limit), setup(limit=limit, source=source) as (client, fake, _):
                before = client.state()
                client.prepare()
                client.close()
                self.assertEqual(client.state(), before)
                self.calls(client.server.lab, fake, 0)

"""Local project discovery uses the committed Vite allowlist, not a model path."""
import json
import threading
import unittest
from unittest.mock import Mock, patch

import test_project_stack
from project import ProjectLab
from project_git import git
from provider import LabError

REQUEST = "给创建订单加个长度限制"
VIEW = "apps/shop/src/OrderEntry.tsx"
STYLE = "apps/shop/src/entry.css"
SECOND = "apps/shop/src/QuickEntry.tsx"
BODY = """import './entry.css'
export const OrderEntry = () => <form><input/><button>创建订单</button></form>
"""


def clarify(notes, previous, scope, turn):
    return {"goal": "新建", "behavior": "限制", "non_goals": "保留", "acceptance": "检查", "question": "", "scope": scope}, "核对", None


class LocatorTest(unittest.TestCase):
    def setUp(self):
        f = self.f = test_project_stack.StackTests()
        self.addCleanup(f.doCleanups)
        f.setUp()
        (f.repo / VIEW).write_text(BODY)
        (f.repo / STYLE).write_text("button { color: orange }")
        (f.repo / f.src).write_text("export default () => <button>查看账单</button>")
        (f.app / "src/token.tsx").write_text("export default () => <p>绝密支付</p>")
        (f.repo / "Other.tsx").write_text("export default () => <button>外部内容</button>")
        self.enterContext(patch("project.edit", side_effect=AssertionError("not authorized")))

    def start(self, joint=True):
        self.f.seed()
        self.lab = ProjectLab(self.f.project(joint=joint), realtime="local")
        self.addCleanup(self.lab.close)
        self.lab.clarifier = Mock(side_effect=clarify)
        self.lab.stream_notes = self.lab.hands_free = True
        self.voice = self.lab.voice_scope

    def action(self, name, **fields):
        return self.lab.action(dict(action=name, revision=self.lab.revision, **fields))

    def wait(self):
        self.lab.worker.join(5)
        self.assertFalse(self.lab.worker.is_alive())
        self.assertFalse(self.f.tasks.exists())
        self.assertEqual(self.lab.voice_scope, self.voice)
        return self.lab.state()

    def locate(self, *notes):
        self.assertEqual(self.action("locate", notes=list(notes))["actions"], ["stop"])
        state = self.wait()
        self.assertFalse(state["error"])
        return state

    def test_joint_scope_is_atomic_and_private(self):
        self.start()
        self.assertTrue(self.lab.state()["hands_free"])
        state = self.locate(REQUEST)
        names = [VIEW, self.f.api]
        self.assertEqual(state["selected"], names)
        self.assertEqual(state["spec"]["scope"], "\n".join(names))
        self.assertEqual([e["file"] for e in state["location"]["reasons"]], names)
        self.assertNotIn("export const", json.dumps(state["location"]))
        self.assertEqual(self.lab.clarifier.call_args.args[:3], ([REQUEST], None, state["spec"]["scope"]))
        self.assertIn("approve", state["actions"])
        self.assertNotIn("locate", state["actions"])
        self.assertIn("locate", self.action("reset")["actions"])

    def test_styles_follow_local_imports_only_for_style_requests(self):
        (self.f.app / "src/other.css").write_text("button { background: blue }")
        self.start(joint=False)
        self.assertEqual(self.locate("把创建订单按钮改成红色")["selected"], [VIEW, STYLE])

    def test_api_reference_does_not_override_visible_target_or_expand_protected_styles(self):
        (self.f.app / "src/api.ts").write_text("export const request = () => 1")
        self.start()
        state = self.locate("给创建订单加长度限制，API 也要校验，保持现有样式")
        self.assertEqual(state["selected"], [VIEW, self.f.api])

    def test_partial_text_is_only_a_hint(self):
        self.start()
        self.assertTrue(self.locate("给订单加个限制")["location"]["candidates"])
        self.assertEqual(self.locate("选第一个")["selected"], [VIEW, self.f.api])

    def test_named_export_in_generic_filename(self):
        (self.f.repo / self.f.src).write_text("export function BillingList() { return <ul/> }")
        self.start()
        self.assertEqual(self.locate("修改 BillingList 组件")["selected"], [self.f.src, self.f.api])

    def test_reachable_component_comes_first_but_duplicate_labels_still_ask(self):
        (self.f.app / "src/main.tsx").write_text('import {Page} from "./Pages"')
        (self.f.app / "src/Pages").mkdir()
        (self.f.app / "src/Pages/index.ts").write_text('export { Page } from "../QuickEntry"')
        (self.f.repo / SECOND).write_text(BODY)
        self.start()
        first = self.locate(REQUEST)
        self.assertFalse(first["selected"])
        self.assertEqual([item["file"] for item in first["location"]["candidates"]], [SECOND, VIEW])
        self.lab.clarifier.side_effect = None
        self.lab.clarifier.return_value = (None, "仅讨论", None)
        chat = self.locate("选择第一个")
        self.assertFalse(chat["location"]["candidates"] or chat["selected"])
        self.assertFalse(self.locate("选第二个")["selected"])

    def global_styles(self, other):
        (self.f.app / "src/main.tsx").write_text(
            "import './entry.css'; import './other.css'; import Entry from './OrderEntry.tsx'"
        )
        (self.f.repo / VIEW).write_text(
            'export default () => <button className="primary buy">Place Order</button>'
        )
        (self.f.repo / STYLE).write_text(".buy:hover { color: green }")
        (self.f.app / "src/other.css").write_text(other)
        (self.f.app / "src/orphan.css").write_text(".buy { color: red }")
        self.start()

    def test_static_class_links_global_css_not_unused_or_similar_names(self):
        self.global_styles(".buy-more { color: red }")
        state = self.locate("把 PLACE ORDER 按钮背景改成蓝色")
        self.assertEqual(state["selected"], [VIEW, STYLE, self.f.api])

    def test_duplicate_styles_do_not_widen_scope(self):
        self.global_styles(".buy { color: red }")
        state = self.locate("给 OrderEntry 改个背景")
        self.assertEqual(state["selected"], [VIEW, self.f.api])

    def test_weak_element_evidence_needs_explicit_selection(self):
        self.start()
        self.assertTrue(self.locate("把输入框变宽")["location"]["candidates"])
        self.assertFalse(self.locate("取消选择")["location"]["candidates"])
        self.assertFalse(self.locate("选第一个")["selected"])
        self.lab.clarifier.assert_not_called()

    def test_ordered_choices_and_original_request(self):
        (self.f.repo / SECOND).write_text(BODY)
        self.start()
        first = self.locate(REQUEST)
        self.assertEqual(first["phase"], "IDLE")
        self.assertFalse(first["selected"] or first["spec"])
        self.assertNotIn("approve", first["actions"])
        candidates = first["location"]["candidates"]
        self.assertEqual([c["file"] for c in candidates], [VIEW, SECOND])
        for invalid in ["选第三个", "不要选第二个", "选第二个吗？"]:
            self.assertEqual(self.locate(invalid)["location"]["candidates"], candidates)
        self.lab.clarifier.assert_not_called()
        final = self.locate("选第二个。", "十个字符")
        self.assertEqual(final["selected"], [SECOND, self.f.api])
        self.assertFalse(final["location"]["candidates"])
        self.assertEqual(self.lab.clarifier.call_args.args[0], [REQUEST, "十个字符"])

    def test_no_fallback_to_secrets_or_unrelated_source(self):
        self.start()
        for text in ["把绝密支付改成创建订单", "改一下外部内容", "改一下发票二维码", "选第一个", "你好"]:
            state = self.locate(text)
            self.assertEqual(state["phase"], "IDLE")
            self.assertFalse(state["selected"] or state["spec"])
            self.assertTrue(state["clarification"])
        self.lab.clarifier.assert_not_called()
        with patch("locator.git", wraps=git) as read:
            self.locate(REQUEST)
            batch = read.call_args.kwargs["data"]
            self.assertIn(VIEW.encode(), batch)
            for path in ("token.tsx", "Other.tsx", self.f.api, "index.html"):
                self.assertNotIn(path.encode(), batch)

    def test_manual_choice_clears_pending_location_and_keeps_manual_reset(self):
        for number in range(4):
            (self.f.app / f"src/X{number}.jsx").write_text(BODY)
        self.start()
        self.assertEqual(len(self.locate(REQUEST)["location"]["candidates"]), 3)
        manual = self.action("select", files=[VIEW, self.f.api])
        self.assertNotEqual(manual["voice_scope"], self.voice)
        self.assertFalse(manual["location"]["candidates"])
        self.assertEqual(self.action("reset")["selected"], manual["selected"])

    def test_feature_gate_untrusted_scope_and_dirty_checkout(self):
        self.start()
        self.lab.hands_free = False
        self.assertNotIn("hands_free", self.lab.state())
        with self.assertRaises(LabError):
            self.action("locate", notes=[REQUEST])
        self.lab.hands_free = True
        for fields in ({"files": [VIEW]}, {"file": VIEW}, {"scope": VIEW}, {"notes": ["确认提交"]}):
            with self.assertRaises(LabError):
                self.action("locate", **({"notes": [REQUEST]} | fields))
        (self.f.repo / VIEW).write_text("changed")
        self.action("locate", notes=[REQUEST])
        state = self.wait()
        self.assertTrue(state["error"])
        self.assertFalse(state["selected"])
        self.lab.clarifier.assert_not_called()

    def test_cancel_chat_and_mismatched_scope_publish_nothing(self):
        self.start()
        entered = threading.Event()

        def delayed(*args):
            entered.set()
            args[-1].cancelled.wait(4)
            return clarify(*args)

        self.lab.clarifier.side_effect = delayed
        self.action("locate", notes=[REQUEST])
        self.assertTrue(entered.wait(4))
        self.assertFalse(self.lab.state()["selected"])
        self.action("stop")
        self.assertFalse(self.wait()["selected"])
        self.lab.clarifier.side_effect = None
        self.lab.clarifier.return_value = (None, "仅讨论", None)
        self.assertFalse(self.locate(REQUEST)["selected"])
        self.lab.clarifier.return_value = clarify([], None, "other.jsx", None)
        self.action("locate", notes=[REQUEST])
        failed = self.wait()
        self.assertTrue(failed["error"])
        self.assertFalse(failed["spec"] or failed["selected"])

"""Static srcdoc contract. Browser tests additionally enforce the network boundary."""

import unittest

from project_preview import render_preview
from provider import LabError

NONCE = "a3" * 16


class PreviewTests(unittest.TestCase):
    def test_requires_one_html_entry_and_a_server_nonce(self):
        self.assertEqual(render_preview({"a.js": "ignored", "a.css": "body{}"}, NONCE), "")
        with self.assertRaises(LabError):
            render_preview({"a.html": "a", "b.html": "b"}, NONCE)
        for nonce in ("", NONCE[:-1], NONCE + '" onload="run()'):
            with self.subTest(nonce=nonce), self.assertRaises(LabError):
                render_preview({"a.html": "hello"}, nonce)

    def test_csp_precedes_styles_and_only_allows_the_generated_nonce(self):
        doc = render_preview({"a.html": '<style nonce="other">p{color:red}</style>'}, NONCE)
        policy = f"default-src 'none'; style-src 'nonce-{NONCE}'; base-uri 'none'; form-action 'none'"
        self.assertIn(f'<meta http-equiv="Content-Security-Policy" content="{policy}">', doc)
        self.assertLess(doc.index(policy), doc.index("<style"))
        self.assertIn(f'<style nonce="{NONCE}">p{{color:red}}</style>', doc)
        self.assertNotIn("other", doc)

    def test_native_details_and_escaped_text(self):
        source = """<!DOCTYPE html><html lang="zh"><head><title>页名</title></head><body class="page">
            <details id="box" open ontoggle="trap()"><summary>展开 &amp; 收起</summary>
            <p hidden class="a&quot;&gt;&lt;img&gt;">&lt;script&gt;今日计划</p></details></body></html>"""
        doc = render_preview({"a.html": source}, NONCE)
        self.assertIn('<body class="page">', doc)
        self.assertIn('<details id="box" open><summary>展开 &amp; 收起</summary>', doc)
        self.assertIn(
            '<p hidden class="a&quot;&gt;&lt;img&gt;">&lt;script&gt;今日计划</p></details>', doc
        )
        for token in ("trap()", "<img", "<script", "页名"):
            self.assertNotIn(token, doc)

    def test_navigation_execution_and_external_markup_are_removed(self):
        source = """
          <meta http-equiv="refresh" content="0;url=trap"><base href="trap">
          <link rel="stylesheet" href="trap.css"><script src="trap">trap()</script>
          <iframe srcdoc="trap">trap</iframe><object data="trap">trap</object>
          <svg><a href="trap">trap</a></svg><img srcset="trap"><video autoplay src="trap"></video>
          <form action="trap"><input type="file"><button formaction="trap">发送</button></form>
          <a href="trap" ping="trap" target="_top">文本</a>
          <h1 style="background:url(trap)" nonce="trap" onclick="trap()">标题</h1>"""
        doc = render_preview({"a.html": source, "trap.js": "trap()"}, NONCE)
        self.assertIn("文本", doc)
        self.assertIn("<h1>标题</h1>", doc)
        for token in ("trap", "<base", "<link", "<script", "<iframe", "<form", "<input", "<svg", "<img"):
            self.assertNotIn(token, doc)
        self.assertEqual(doc.count("<meta"), 1)

    def test_only_selected_styles_at_local_link_slots(self):
        source = """
          <style>/* before */</style>
          <link rel="stylesheet" href="missing.css">
          <style>/* middle */</style>
          <link rel="stylesheet" href="../styles/one.css?v=1">
          <style>/* after */</style>"""
        sources = {"ui/a.html": source, "styles/one.css": "/* one */", "other.css": "/* two */"}
        doc = render_preview(sources, NONCE)
        self.assertNotIn("missing", doc)
        self.assertEqual(doc.count(f'<style nonce="{NONCE}">'), 5)
        expected = ["before", "middle", "one", "after", "two"]
        indices = [doc.index(f"/* {name} */") for name in expected]
        self.assertEqual(indices, sorted(indices))

    def test_nested_inert_content_stays_inert(self):
        source = """<template><template></template><style>body{display:none}</style>
          <h1>ignored</h1></template><details><summary>visible</summary></details>"""
        doc = render_preview({"a.html": source}, NONCE)
        self.assertNotIn("ignored", doc)
        self.assertNotIn("<style", doc)
        self.assertIn("<details><summary>visible</summary></details>", doc)

    def test_first_link_sets_cascade_order_even_with_reversed_selection(self):
        source = """<link rel="stylesheet" href="/two.css"><link rel="stylesheet" href="one.css">
            <link rel="stylesheet" href="two.css">"""
        doc = render_preview({"one.css": ".one{}", "two.css": ".two{}", "a.html": source}, NONCE)
        self.assertEqual(doc.count("<style"), 2)
        self.assertLess(doc.index(".two{}"), doc.index(".one{}"))

    def test_nested_site_can_link_to_css_from_its_own_root(self):
        source = '<link rel="stylesheet" href="/base.css"><style>/* last */</style>'
        doc = render_preview({"ui/a.html": source, "ui/base.css": ".base{}"}, NONCE)
        self.assertLess(doc.index(".base{}"), doc.index("/* last */"))

    def test_escape_every_less_than_sign_in_raw_css(self):
        css = '</StYlE><img src=x><style>h1::before {content:"<"}'
        doc = render_preview({"a.html": '<style>p:before{content:"<"}</style>', "a.css": css}, NONCE)
        self.assertEqual(doc.lower().count("</style"), 2)
        self.assertEqual(doc.count("<style"), 2)
        self.assertNotIn("<img", doc)
        self.assertEqual(doc.count(r"\3c "), 5)

    def test_text_in_hidden_elements_cannot_swallow_following_styles_and_body(self):
        for section in (
            "<title>Embed <iframe></title>",
            '<iframe src="x">No <iframe> support</iframe>',
            "<textarea>Write <script> safely</textarea>",
            "<noscript>Example <title></noscript>",
        ):
            with self.subTest(section=section):
                doc = render_preview(
                    {"a.html": section + "<style>h1{color:red}</style><h1>今日计划</h1>"}, NONCE
                )
                self.assertIn("<body><h1>今日计划</h1></body>", doc)
                self.assertIn(">h1{color:red}</style>", doc)

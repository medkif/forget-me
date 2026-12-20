"""Checks on the shipped UI: no external resources, no inline code, no HTML injection sinks."""

import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "frontend"


class _Refs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


def all_scripts():
    """Every shipped script, so a new module cannot skip the checks below."""
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(STATIC.glob("*.js"))}


class StaticUiTests(unittest.TestCase):
    def test_expected_files_exist(self):
        for name in ("index.html", "app.js", "letters.js", "style.css"):
            self.assertTrue((STATIC / name).is_file(), name)

    def test_no_external_urls_anywhere(self):
        for path in STATIC.iterdir():
            text = path.read_text(encoding="utf-8")
            if path.name == "guide.js":
                # The one allowed link: a new-tab link to Google Takeout, opened by the user.
                text = text.replace('"https://takeout.google.com/"', "")
            self.assertIsNone(re.search(r"https?://|//cdn|@import\s+url\(\s*[\"']?(?!data:)", text),
                              f"external reference in {path.name}")

    def test_no_external_fonts_or_images(self):
        text = read("style.css") + read("index.html")
        self.assertNotIn("fonts.googleapis", text)
        self.assertNotIn("url(http", text)

    def test_page_has_no_inline_script_or_style(self):
        parser = _Refs()
        parser.feed(read("index.html"))
        for tag, attrs in parser.tags:
            if tag == "script":
                self.assertIn("src", attrs, "inline <script> is blocked by the CSP")
                self.assertEqual(attrs.get("src"), "app.js")
                self.assertEqual(attrs.get("type"), "module")
            if tag == "style":
                self.fail("inline <style> is blocked by the CSP")
            for name in attrs:
                self.assertFalse(name.startswith("on"), f"inline handler {name} on <{tag}>")
            if tag == "link" and attrs.get("rel") == "stylesheet":
                self.assertEqual(attrs.get("href"), "style.css")
        self.assertNotIn(' style="', read("index.html"))

    def test_no_html_injection_sinks_in_script(self):
        for name, js in all_scripts().items():
            for pattern in (r"\.innerHTML\s*=", r"\.outerHTML\s*=", r"insertAdjacentHTML",
                            r"document\.write", r"\beval\(", r"new Function\("):
                self.assertIsNone(re.search(pattern, js), f"{pattern} in {name}")

    def test_token_is_checked_before_it_is_sent_in_a_header(self):
        js = read("app.js")
        self.assertIn("TOKEN_PATTERN", js)
        self.assertIn("missing its access token", js)

    def test_chosen_file_is_shown_in_its_own_status_element(self):
        js = read("app.js")
        self.assertIn("function showChosen", js)
        self.assertIn('showChosen(file.name, "reading")', js)
        self.assertIn('$("chosen").textContent', js)
        self.assertIn('id="chosen"', read("index.html"))
        self.assertIn(".chosen", read("style.css"))

    def test_second_file_is_refused_while_one_is_being_analyzed(self):
        js = read("app.js")
        self.assertIn("let busy = false", js)
        self.assertIn("if (busy)", js)
        self.assertIn("busy = false", js)

    def test_docs_do_not_show_a_token_that_can_be_copied_wrongly(self):
        readme = (STATIC.parent / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("?t=\u2026", readme)

    def test_script_uses_only_same_origin_requests(self):
        for name, js in all_scripts().items():
            self.assertIsNone(re.search(r"fetch\(\s*[\"'`]https?:", js), name)
            # Copying the request letter is the one allowed navigator call. It writes to the
            # local clipboard only. Anything else on navigator (sendBeacon and so on) fails.
            rest = js.replace("navigator.clipboard.writeText(", "")
            self.assertIsNone(re.search(r"new\s+WebSocket|XMLHttpRequest|sendBeacon|navigator\.", rest),
                              name)

    def test_only_local_modules_are_imported(self):
        imports = re.findall(r"^import .* from \"([^\"]+)\";", read("app.js"), re.M)
        self.assertEqual(imports, ["./letters.js", "./guide.js"])
        self.assertIsNone(re.search(r"^\s*import\b", read("letters.js"), re.M))
        self.assertIsNone(re.search(r"^\s*import\b", read("guide.js"), re.M))

    def test_steps_are_pages_with_a_step_list(self):
        html = read("index.html")
        for n in range(1, 8):
            self.assertIn(f'<section id="step-{n}" class="step"', html)
            self.assertIn(f'id="step-{n}-title"', html)
        for element_id in ("step-list", "step-count", "step-back", "step-next"):
            self.assertIn(f'id="{element_id}"', html)
        js = read("app.js")
        self.assertIn('const STEP_KEY = "forgetme.step"', js)
        self.assertIn("function showStep", js)
        self.assertIn("function stepOpen", js)
        # Steps 4 to 7 need the companies found, so they stay shut until a file is read.
        self.assertIn("n <= 3 || hasResults()", js)
        self.assertIn('setAttribute("aria-current", "step")', js)
        self.assertIn(".step-link", read("style.css"))

    def test_name_and_email_are_asked_once_in_step_one(self):
        html = read("index.html")
        step1 = html.split('id="step-1"')[1].split('id="step-2"')[0]
        self.assertIn('id="draft-name"', step1)
        self.assertIn('id="draft-email"', step1)
        self.assertNotIn('id="letter-name"', html)

    def test_zip_files_are_refused_before_they_are_read_as_mail(self):
        js = read("app.js")
        self.assertIn("async function looksLikeZip", js)
        self.assertIn(r"/\.zip$/i", js)
        self.assertIn("0x50 && head[1] === 0x4b && head[2] === 0x03 && head[3] === 0x04", js)
        self.assertIn('throw new Error(guideText("zipError"))', js)
        self.assertIn("zipError:", read("guide.js"))

    def test_takeout_guide_is_step_two(self):
        html = read("index.html")
        step2 = html.split('id="step-2"')[1].split('id="step-3"')[0]
        for element_id in ("step-2-title", "welcome-intro", "welcome-steps", "welcome-privacy"):
            self.assertIn(f'id="{element_id}"', step2)
        guide = read("guide.js")
        self.assertIn("takeout.google.com", guide)
        self.assertIn("All mail Including Spam and Trash.mbox", guide)

    def test_app_is_english_only(self):
        html = read("index.html")
        self.assertIn('<html lang="en">', html)
        self.assertNotIn("Svenska", html)
        self.assertNotIn('id="lang-', html)
        for name, js in all_scripts().items():
            self.assertNotIn("navigator.language", js, name)
            self.assertIsNone(re.search(r"^\s*sv: \{", js, re.M), name)

    def test_request_letter_section_is_wired(self):
        html = read("index.html")
        for element_id in ("letter-type", "letter-subject", "letter-body", "copy-subject",
                           "copy-letter", "copy-status"):
            self.assertIn(f'id="{element_id}"', html)
        js = read("app.js")
        self.assertIn("function copyField", js)
        self.assertIn('copyField("letter-body", "Letter")', js)

    def test_rows_show_they_open_the_details_panel(self):
        js = read("app.js")
        self.assertIn('class: "row-link"', js)
        self.assertIn("Open details for", js)
        self.assertIn("table-hint", read("index.html"))
        self.assertIn("button.row-link", read("style.css"))

    def test_open_panel_makes_room_instead_of_covering_the_table(self):
        js = read("app.js")
        self.assertIn('document.body.classList.add("detail-open")', js)
        self.assertIn('document.body.classList.remove("detail-open")', js)
        css = read("style.css")
        self.assertRegex(css, r"body\.detail-open main \{ margin-right: var\(--detail-width\); \}")
        # max-width has no effect on inline elements, so truncated cells must be inline-block.
        self.assertRegex(css, r"\.ellipsis \{\s*display: inline-block;")

    def test_letters_cover_both_requests_and_send_nothing(self):
        js = read("letters.js")
        self.assertIn("Article 17", js)
        self.assertIn("Article 15", js)
        self.assertIn("Article 12(3)", js)
        self.assertIn("[Your full name]", js)
        self.assertIsNone(re.search(r"\bfetch\(|\bdocument\.|\bwindow\.|mailto:", js))

    def test_quit_button_appears_only_in_the_desktop_app(self):
        # Hidden in the page; app.js shows it, and starts the heartbeat, only when /api/app says desktop.
        self.assertRegex(read("index.html"), r'<button id="quit"[^>]*\bhidden\b')
        js = read("app.js")
        self.assertIn('api("/api/app")', js)
        self.assertRegex(js, r'if \(!info\.desktop\) return;\s*\$\("quit"\)\.hidden = false;')
        self.assertIn('api("/api/quit", { method: "POST" })', js)
        self.assertIn("info.heartbeat_seconds * 1000", js)


class PrivacySearchUiTests(unittest.TestCase):
    def test_prompt_names_every_column_of_the_download(self):
        from forgetme.export import AI_FIELDS
        js = read("app.js")
        prompt = re.search(r"const PRIVACY_PROMPT = `(.*?)`;", js, re.S)
        self.assertIsNotNone(prompt)
        for field in AI_FIELDS:
            self.assertIn(field, prompt.group(1), field)

    def test_prompt_has_no_links(self):
        js = read("app.js")
        prompt = re.search(r"const PRIVACY_PROMPT = `(.*?)`;", js, re.S).group(1)
        self.assertNotIn("http", prompt)

    def test_find_button_is_in_the_address_step_only(self):
        html = read("index.html")
        before, rest = html.split('<section id="step-5"')
        step5, after = rest.split('<section id="step-6"')
        self.assertNotIn('id="find-privacy-emails"', before)
        self.assertIn('id="find-privacy-emails"', step5)
        self.assertNotIn('id="find-privacy-emails"', after)
        self.assertNotIn('id="export-ai"', html)

    def test_copy_prompt_reports_next_to_its_button(self):
        # The letter's status line is in the details panel, which is shut in step 5.
        self.assertIn('copyField("privacy-prompt", "Prompt", "prompt-status")', read("app.js"))
        self.assertIn('id="prompt-status"', read("index.html"))


if __name__ == "__main__":
    unittest.main()

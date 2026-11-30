"""Autofill: screening question text -> candidate_facts value, then fill the form.

Absolute rule: if a required value is blank in facts, DO NOT guess. Return the
missing field so the caller fails that application and emails it.
Never type PAN/Aadhaar/passwords anywhere.

Only Naukri in-platform apply is supported; company-portal jobs are external and
always go to the inbox for manual application.
"""

from __future__ import annotations

import re
import time

from .facts import Facts
from .logging_setup import get_logger
from .textutil import normalize_ws

log = get_logger("jobagent.autofill")


class Autofill:
    def __init__(self, facts: Facts, llm=None):
        self.facts = facts
        self.llm = llm

    def resolve(self, question: str) -> tuple[str | None, str | None]:
        """Deterministic first. Returns (value, fact_key). (None, key) = known-but-blank."""
        value, key = self.facts.answer_for_question(question)
        if value is not None:
            return value, key
        if key is not None:
            return None, key
        return None, None

    @staticmethod
    def _dedupe(items: list[str]) -> list[str]:
        return list(dict.fromkeys(items))

    def _set_input(self, element, value: str) -> None:
        try:
            tag = element.evaluate("e => e.tagName.toLowerCase()")
            if tag == "select":
                try:
                    element.select_option(label=str(value))
                    return
                except Exception:  # noqa: BLE001
                    element.select_option(value=str(value))
                    return
            element.fill(str(value))
        except Exception as e:  # noqa: BLE001
            log.debug("set_input failed: %s", e)

    # ---- Naukri questions -------------------------------------------------
    def fill_naukri_questions(self, page, facts: Facts) -> list[str]:
        """Answer Naukri recruiter questions. Handles two surfaces:

        1. Chatbot modal (.chatbot_MessageContainer): bot messages in
           li.botItem .botMsg, answer box is a contenteditable div
           (NOT input/textarea/select). Loop: read last question, resolve,
           type + Enter, wait for the next question, up to 10 turns.
        2. Legacy inline blocks (.qa-question/.form-group/.question) with
           real inputs — previous behavior, kept as fallback.
        """
        missing: list[str] = []
        chats = []
        try:
            chats = page.query_selector_all(".chatbot_MessageContainer")
        except Exception:  # noqa: BLE001
            chats = []
        if chats:
            for chat in chats:
                miss = self._fill_naukri_chat(page, chat, facts)
                missing += miss
            return self._dedupe(missing)
        for block in page.query_selector_all(".qa-question, .form-group, .question"):
            try:
                label = (block.inner_text() or "")
                inp = block.query_selector("input, textarea, select")
                if not inp:
                    continue
                value, key = self.resolve(label)
                if value is None:
                    if key:
                        missing.append(key)
                    continue
                self._set_input(inp, value)
                time.sleep(0.2)
            except Exception:  # noqa: BLE001
                continue
        return missing

    def _naukri_bot_texts(self, chat) -> list[str]:
        try:
            nodes = chat.query_selector_all("li.botItem .botMsg, .botMsg span")
        except Exception:  # noqa: BLE001
            return []
        texts: list[str] = []
        for n in nodes or []:
            try:
                t = normalize_ws(n.inner_text() or "")
            except Exception:  # noqa: BLE001
                continue
            if t and t not in texts:
                texts.append(t)
        return texts

    def _naukri_chat_box(self, page, chat):
        """The answer widget: contenteditable div first, then classic inputs."""
        for sel in ("[contenteditable='true']", "[contenteditable=true]",
                    "div.textArea", "textarea", "input[type='text'], input:not([type])"):
            try:
                box = chat.query_selector(sel)
                if box:
                    return box
            except Exception:  # noqa: BLE001
                continue
        try:
            return page.query_selector("[contenteditable='true']")
        except Exception:  # noqa: BLE001
            return None

    def _fill_naukri_chat(self, page, chat, facts: Facts) -> list[str]:
        missing: list[str] = []
        seen_count = 0
        for _ in range(10):
            texts = self._naukri_bot_texts(chat)
            if len(texts) < seen_count:
                seen_count = len(texts)
            new_texts = texts[seen_count:] or texts[-1:]
            question = ""
            for t in reversed(new_texts):
                value, key = self.resolve(t)
                if value is not None or key is not None:
                    question = t
                    break
            if not question:
                # Nothing answerable among new messages. If the latest message
                # is a question we cannot map, fail loudly; greetings (no "?")
                # mean the turn is over.
                latest = texts[-1] if texts else ""
                if "?" in latest:
                    missing.append(f"question: {normalize_question(latest)[:80]}")
                    return self._dedupe(missing)
                return self._dedupe(missing)
            value, key = self.resolve(question)
            if value is None:
                missing.append(key or f"question: {normalize_question(question)[:80]}")
                return self._dedupe(missing)
            box = self._naukri_chat_box(page, chat)
            if box is None:
                missing.append(key or f"question: {normalize_question(question)[:80]}")
                return self._dedupe(missing)
            self._send_chat(box, value)
            time.sleep(2.5)
            updated = self._naukri_bot_texts(chat)
            if len(updated) <= len(texts):
                # No follow-up question (yet) — re-read once after a longer wait
                # in case the bot is slow, then stop; Save handles the rest.
                time.sleep(2.5)
                updated = self._naukri_bot_texts(chat)
                if len(updated) <= len(texts):
                    seen_count = len(updated)
                    break
            seen_count = len(texts)
        return self._dedupe(missing)

    @staticmethod
    def _send_chat(box, value: str) -> None:
        """Type into a contenteditable chat box and send with Enter."""
        text = str(value)
        try:
            box.click()
        except Exception:  # noqa: BLE001
            pass
        try:
            box.fill(text)
        except Exception:  # noqa: BLE001
            try:
                box.evaluate(
                    "(e, v) => { e.focus(); document.execCommand"
                    "('insertText', false, v); e.dispatchEvent("
                    "new InputEvent('input', {bubbles: true})); }", text)
            except Exception:  # noqa: BLE001
                log.debug("chat fill failed")
                return
        try:
            box.press("Enter")
        except Exception:  # noqa: BLE001
            try:
                box.evaluate(
                    "e => e.dispatchEvent(new KeyboardEvent('keydown', "
                    "{key: 'Enter', bubbles: true}))")
            except Exception:  # noqa: BLE001
                log.debug("chat send failed")


def normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()

"""Shipped UI messages have usable translations and retain Qt substitutions."""

import ast
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PLURALS = {"en": 2, "de": 2, "es": 2, "fr": 2, "it": 2, "ja": 1, "pl": 3, "pt_BR": 2, "ru": 3, "zh_CN": 1}


def literal_sources(files, function=r"\btr"):
    literal = r'"(?:\\.|[^"\\])*"'
    calls = function + r"\(\s*"
    if function == r"\btr":
        calls += r"|\b(?:QT_TRANSLATE_NOOP|QCoreApplication::translate|rlTr)\(\s*" + literal + r"\s*,\s*"
    pattern = re.compile(r"(?:" + calls + r")((?:" + literal + r"\s*)+)")
    return {
        "".join(ast.literal_eval(part) for part in re.findall(literal, match.group(1)))
        for path in files
        for match in pattern.finditer(path.read_text(encoding="utf-8"))
    }


NUTS_MILK_FILES = tuple(
    path for path in (ROOT / "plugins/games/nuts_milk").rglob("*") if path.suffix in {".cpp", ".hpp"}
)
NUTS_MILK_SOURCES = literal_sources(NUTS_MILK_FILES)
NUTS_MILK_QOBJECT_SOURCES = literal_sources(NUTS_MILK_FILES, r"\bQObject::tr")


def allows_english_fallback(language, context, source):
    if language in {"ru", "en"}:
        return False
    if context.startswith("rl::nuts_milk::"):
        return source in NUTS_MILK_SOURCES
    if context == "QObject":
        return source in NUTS_MILK_QOBJECT_SOURCES
    return context == "rl::editors::SequencerEditor" and source == "Drag a note up or down"


class TranslationCatalogTests(unittest.TestCase):
    def test_active_messages_are_complete_and_preserve_qt_placeholders(self):
        for path in sorted((ROOT / "resources/i18n").glob("*.ts")):
            catalog = ET.parse(path).getroot()
            language = catalog.attrib["language"]
            for context in catalog.findall("context"):
                for message in context.findall("message"):
                    source = message.findtext("source", "")
                    translation = message.find("translation")
                    if translation is not None and translation.get("type") in {"vanished", "obsolete"}:
                        continue
                    with self.subTest(language=language, context=context.findtext("name"), source=source):
                        self.assertIsNotNone(translation)
                        if translation.get("type") == "unfinished" and allows_english_fallback(
                            language, context.findtext("name", ""), source
                        ):
                            continue
                        self.assertNotEqual("unfinished", translation.get("type"))
                        forms = translation.findall("numerusform") if message.get("numerus") == "yes" else [translation]
                        self.assertEqual(PLURALS[language] if message.get("numerus") == "yes" else 1, len(forms))
                        for form in forms:
                            text = "".join(form.itertext())
                            self.assertTrue(text.strip())
                            self.assertEqual(
                                set(re.findall(r"%L?(?:\d+|n)", source)), set(re.findall(r"%L?(?:\d+|n)", text))
                            )

    def test_literal_messages_are_present_in_every_non_english_catalog(self):
        files = [
            path
            for folder in ("src", "plugins", "installer/src")
            for path in (ROOT / folder).rglob("*")
            if path.suffix in {".cpp", ".hpp"}
        ]
        required = literal_sources(files)
        catalogs = sorted((ROOT / "resources/i18n").glob("*.ts"))
        self.assertEqual(set(PLURALS), {ET.parse(path).getroot().get("language") for path in catalogs})
        for path in catalogs:
            catalog = ET.parse(path).getroot()
            # English is the source language; its catalog contains plurals only.
            if catalog.get("language") == "en":
                continue
            sources = {
                message.findtext("source")
                for message in catalog.findall(".//message")
                if message.find("translation") is not None
                and message.find("translation").get("type") not in {"vanished", "obsolete"}
            }
            with self.subTest(language=catalog.get("language")):
                self.assertEqual([], sorted(required - sources))


class NutsMilkTranslationCoverageTests(unittest.TestCase):
    def test_literal_messages_are_present_in_the_russian_catalog(self):
        catalog = ET.parse(ROOT / "resources/i18n/retrolarium_studio_ru.ts")
        sources = {
            message.findtext("source")
            for message in catalog.findall(".//message")
            if message.find("translation").get("type") not in {"vanished", "obsolete"}
        }
        files = list((ROOT / "plugins/games/nuts_milk").rglob("*.cpp"))
        files.append(ROOT / "src/editors/sequencer_editor.cpp")
        self.assertEqual([], sorted(literal_sources(files) - sources))

    def test_channel_labels_have_translations_in_the_runtime_context(self):
        catalog = ET.parse(ROOT / "resources/i18n/retrolarium_studio_ru.ts")
        context = next(
            c for c in catalog.findall("context") if c.findtext("name") == "rl::nuts_milk::NutsMilkMusicModel"
        )
        messages = {m.findtext("source"): m.findtext("translation") for m in context.findall("message")}
        for label in ("Pulse 1", "Pulse 2", "Triangle"):
            self.assertTrue(messages[label])
            self.assertNotEqual(label, messages[label])


if __name__ == "__main__":
    unittest.main()

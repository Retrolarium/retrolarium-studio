"""Shipped UI messages have usable translations and retain Qt substitutions."""

import ast
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PLURALS = {"en": 2, "de": 2, "es": 2, "fr": 2, "it": 2, "ja": 1, "pl": 3, "pt_BR": 2, "ru": 3, "zh_CN": 1}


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
                        self.assertNotEqual("unfinished", translation.get("type"))
                        forms = translation.findall("numerusform") if message.get("numerus") == "yes" else [translation]
                        self.assertEqual(PLURALS[language] if message.get("numerus") == "yes" else 1, len(forms))
                        for form in forms:
                            text = "".join(form.itertext())
                            self.assertTrue(text.strip())
                            self.assertEqual(
                                set(re.findall(r"%L?(?:\d+|n)", source)), set(re.findall(r"%L?(?:\d+|n)", text))
                            )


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
        literal = r'"(?:\\.|[^"\\])*"'
        pattern = re.compile(r"\btr\(\s*((?:" + literal + r"\s*)+)")
        for path in files:
            for match in pattern.finditer(path.read_text(encoding="utf-8")):
                source = "".join(ast.literal_eval(part) for part in re.findall(literal, match.group(1)))
                with self.subTest(path=path.name, source=source):
                    self.assertIn(source, sources)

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

"""Shipped UI messages have usable translations and retain Qt substitutions."""

import ast
from pathlib import Path
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
PLURALS = {
    "ar": 6,
    "cs": 3,
    "de": 2,
    "en": 2,
    "es": 2,
    "es_419": 2,
    "fr": 2,
    "id": 1,
    "it": 2,
    "ja": 1,
    "ko": 1,
    "pl": 3,
    "pt_BR": 2,
    "ru": 3,
    "th": 1,
    "tr": 1,
    "uk": 3,
    "vi": 1,
    "zh_CN": 1,
    "zh_TW": 1,
}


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


class TranslationCatalogTests(unittest.TestCase):
    def test_selectable_languages_match_the_built_catalogs(self):
        cmake = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
        languages = re.search(r"set\(studio_languages\s+([^)]+)\)", cmake)
        self.assertIsNotNone(languages)
        header = (ROOT / "src/sdk/languages.hpp").read_text(encoding="utf-8")
        selectable = re.findall(r'\{\s*QStringLiteral\("([^"]+)"\)\s*,', header)
        self.assertCountEqual(PLURALS.keys(), languages.group(1).split())
        self.assertCountEqual(PLURALS.keys(), selectable)

    def test_active_messages_are_complete_and_preserve_qt_placeholders(self):
        for path in sorted((ROOT / "resources/i18n").glob("*.ts")):
            catalog = ET.parse(path).getroot()
            language = catalog.attrib["language"]
            self.assertEqual(f"retrolarium_studio_{language}.ts", path.name)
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
                            self.assertCountEqual(
                                re.findall(r"%L?(?:\d+|n)", source), re.findall(r"%L?(?:\d+|n)", text)
                            )
                            self.assertEqual(
                                re.findall(r"\*\.\w+|;;|<br>", source),
                                re.findall(r"\*\.\w+|;;|<br>", text),
                            )

    def test_catalogs_share_runtime_contexts_and_plural_keys(self):
        def keys(language):
            catalog = ET.parse(ROOT / f"resources/i18n/retrolarium_studio_{language}.ts")
            return {
                (context.findtext("name"), message.findtext("source"), message.get("numerus") == "yes")
                for context in catalog.findall("context")
                for message in context.findall("message")
                if message.find("translation").get("type") not in {"vanished", "obsolete"}
            }

        reference = keys("ru")
        for language in PLURALS:
            with self.subTest(language=language):
                expected = {key for key in reference if key[2]} if language == "en" else reference
                self.assertEqual(keys(language), expected)

    def test_literal_messages_are_present_in_every_non_english_catalog(self):
        files = [
            path
            for folder in ("src", "plugins", "installer/src")
            for path in (ROOT / folder).rglob("*")
            if path.suffix in {".cpp", ".hpp"}
        ]
        required = literal_sources(files)
        catalogs = sorted((ROOT / "resources/i18n").glob("*.ts"))
        self.assertCountEqual(PLURALS, [ET.parse(path).getroot().get("language") for path in catalogs])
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

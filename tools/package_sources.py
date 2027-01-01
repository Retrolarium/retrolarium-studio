"""Write the corresponding-source index for a coordinated Studio build."""

import json
from pathlib import Path

from build_targets import CRT_SOURCE

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def source_index(commits, longreach):
    lines = [
        "# Retrolarium Studio build sources",
        "",
        "Use these revisions together. Keep the three Retrolarium checkouts side by side.",
        "",
    ]
    for name in ("studio", "kit", "core"):
        commit = commits[name]
        lines.append(f"- [{name} at `{commit}`](https://github.com/Retrolarium/retrolarium-{name}/tree/{commit})")
    base = f"https://github.com/Retrolarium/retrolarium-studio/tree/{commits['studio']}"
    qt = "https://github.com/OpenKaryon/longreach-qt"
    url = qt + "/tree/"
    if len(set(longreach.values())) == 1:
        lines.append(f"- [Longreach Qt recipes and patches]({url}{next(iter(longreach.values()))})")
    else:
        for target, commit in sorted(longreach.items()):
            lines.append(f"- [Longreach Qt for {target} at {commit}]({url}{commit})")
    for target, profile in read("tools/build/targets.json").items():
        if target in longreach and "longreach_crt" in profile:
            rev = profile["longreach_crt"]["revision"]
            recipe = f"{qt}/blob/{longreach[target]}/{CRT_SOURCE}"
            lines.append(f"- [Longreach CRT repository and commit for {target} at {rev}]({recipe})")
    lines.extend(
        [
            f"- [Build and relink instructions]({base}/docs/developing.md)",
            f"- [SDK reviews and remaining prerequisites]({base}/packaging/reviews)",
            f"- [Windows runtime and MAME adaptations]({base}/tools/windows)",
            f"- [macOS MAME frame bridge]({base}/tools/mame/macos)",
            f"- [Static Qt relink procedure]({base}/packaging/reviews/relink.md)",
            "",
            "## Pinned downloads",
            "",
            "Hashes identify the downloaded files. The list includes build tools and binary inputs. "
            "See the SDK reviews for corresponding sources and redistribution requirements.",
            "",
            "| Input | SHA-256 |",
            "| --- | --- |",
        ]
    )
    downloads = read("tools/windows/inputs.lock.json")["downloads"]
    for legacy in ("catalog", "xwin", "crt-x86", "crt-x64", "ffi_headers"):
        downloads.pop(legacy)
    downloads.update(read("tools/windows/longreach-inputs.json"))
    downloads.update(read("tools/build/inputs.lock.json")["downloads"])
    for name, path in (("Qt", "qt-llvm-extra"), ("LLVM", "llvm-runtime")):
        archive = read(f"resources/licenses/{path}/manifest.json")
        downloads[name] = {"url": archive["archive_url"], "sha256": archive["archive_sha256"]}
    for item in read("resources/licenses/linux-x11/manifest.json")["components"]:
        downloads[item["archive"]] = {"url": item["url"], "sha256": item["archive_sha256"]}
    downloads.update(read("resources/licenses/posix-python/manifest.json")["downloads"])
    for name, item in sorted(downloads.items()):
        lines.append(f"| [{name}]({item['url']}) | `{item['sha256']}` |")
    kit = read("../retrolarium-kit/src/retrolarium_kit/core/toolchains/manifest.json")
    lines.extend(["", "## Assemblers", ""])
    for name, item in kit["components"].items():
        lines.append(f"- [{name} {item['version']}]({item['source']})")
    lines.extend(
        [
            "",
            "Fetch p2bin submodules recursively at their recorded gitlinks. The installed Kit "
            "toolchain manifest identifies the host-specific AS source archive and SHA-256. "
            "The archive is distributed alongside its tools.",
            "",
        ]
    )
    return "\n".join(lines)

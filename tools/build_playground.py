"""Bundle the sargam package and a few examples for the browser playground.

The playground (docs/playground/index.html) is served as static files, e.g. by GitHub Pages from
docs/, which cannot reach the package folder. So the package is zipped next to the page and
unpacked into Pyodide's file system when the page loads.

The zip is deterministic (sorted entries, fixed timestamps): rebuilding an unchanged package gives
identical bytes, and tests/test_playground.py fails if the zip is out of date.

    python tools/build_playground.py
"""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "docs" / "playground" / "sargam.zip"
EXAMPLES = [
    "hello_bhupali.sargam",
    "hello_yaman.sargam",
    "hello_gaud-sarang.sargam",
    "countdown_malkauns.sargam",
    "fizzbuzz_yaman.sargam",
    "fibonacci_bhairav.sargam",
    "quine_yaman.sargam",
]
FIXED_TIME = (2026, 12, 18, 18, 0, 0)  # the start of the build window


def bundle_files() -> list[tuple[str, bytes]]:
    """(name in the zip, contents) for everything the playground needs, in a fixed order."""
    package = ROOT / "sargam"
    sources = [p for p in package.rglob("*") if p.suffix in (".py", ".toml")]
    sources += [ROOT / "examples" / name for name in EXAMPLES]
    # Text with Unix line endings, so a checkout that converts them builds the same bytes.
    return sorted(
        (p.relative_to(ROOT).as_posix(), p.read_bytes().replace(b"\r\n", b"\n")) for p in sources
    )


def build() -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in bundle_files():
            info = zipfile.ZipInfo(name, FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, data)
    return buffer.getvalue()


def main() -> None:
    data = build()
    BUNDLE.write_bytes(data)
    print(f"wrote {BUNDLE.relative_to(ROOT)}: {len(data) / 1024:.0f} KiB")


if __name__ == "__main__":
    main()

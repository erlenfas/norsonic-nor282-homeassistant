"""Build the manual installation ZIP from the integration manifest."""

import argparse
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "nor282"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag", help="Require a matching GitHub release tag, e.g. v0.1.0")
    args = parser.parse_args()

    manifest = json.loads((COMPONENT / "manifest.json").read_text())
    version = manifest["version"]
    if not re.fullmatch(
        r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}(?:[ab][1-9][0-9]*)?", version
    ):
        parser.error(f"Expected a version like 0.1.0, 0.1.0a1 or 0.1.0b1, got {version!r}")
    if args.tag is not None and args.tag != f"v{version}":
        parser.error(f"Expected tag v{version} from manifest.json, got {args.tag!r}")

    requirements = (ROOT / "requirements-dev.txt").read_text().splitlines()
    for dependency in manifest["requirements"]:
        if dependency not in requirements:
            parser.error(f"Missing {dependency} in requirements-dev.txt")

    if not (COMPONENT / "NOTICE").read_text().endswith((ROOT / "LICENSE").read_text()):
        parser.error("The integration NOTICE must include the current LICENSE")

    files = [
        COMPONENT / "NOTICE",
        *COMPONENT.glob("*.py"),
        COMPONENT / "manifest.json",
        COMPONENT / "services.yaml",
        COMPONENT / "strings.json",
        *COMPONENT.glob("translations/*.json"),
        *COMPONENT.glob("brand/*.png"),
    ]
    if json.loads((COMPONENT / "strings.json").read_text()) != json.loads(
        (COMPONENT / "translations/en.json").read_text()
    ):
        parser.error("English translations differ from strings.json")
    for name in ("__init__.py", "brand/icon.png", "brand/icon@2x.png"):
        if not (COMPONENT / name).is_file():
            parser.error(f"Missing {name}")

    archive = ROOT / "dist" / f"nor282-local-{version}.zip"
    archive.parent.mkdir(exist_ok=True)
    with ZipFile(archive, "w", ZIP_DEFLATED) as output:
        for path in sorted(files):
            output.write(path, path.relative_to(ROOT))
    print(archive)


if __name__ == "__main__":
    main()

"""Collect the license notices supplied by the build environment's packages."""
from importlib.metadata import distributions
from pathlib import Path


def main():
    sections = []
    for dist in sorted(distributions(), key=lambda item: item.metadata["Name"].lower()):
        sections.append(f"=== {dist.metadata['Name']} {dist.version} ===")
        for item in dist.files or ():
            if item.name.lower().startswith(("license", "licence", "copying", "notice")) and (
                ".dist-info/" in item.as_posix() or ".egg-info/" in item.as_posix()
            ):
                sections.append(dist.locate_file(item).read_text(encoding="utf-8", errors="replace"))
    output = Path("dist/THIRD-PARTY-NOTICES.txt")
    output.parent.mkdir(exist_ok=True)
    output.write_text("\n\n".join(sections) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()

from zipfile import ZipFile, BadZipFile


def discover_packs(folders):
    found = {}
    for folder in folders:
        try:
            paths = list(folder.iterdir())
        except OSError:
            continue
        for path in paths:
            if path.suffix.lower() not in {".mrpack", ".zip"} or not path.is_file():
                continue
            try:
                with ZipFile(path) as archive:
                    names = set(archive.namelist())
                if path.suffix.lower() == ".mrpack":
                    valid = "modrinth.index.json" in names
                else:
                    valid = "manifest.json" in names or any(n.startswith("mods/") for n in names)
                if valid:
                    found[str(path.resolve())] = path.name
            except (OSError, BadZipFile):
                continue
    return [{"path": p, "name": n} for p, n in sorted(found.items(), key=lambda item: item[1].lower())]

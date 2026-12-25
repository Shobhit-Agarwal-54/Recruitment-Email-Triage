"""Terminal version:  python -m app.cli import FOLDER_OR_FILES   |   python -m app.cli list"""
import sys
from pathlib import Path

from app import config, db as store
from app.deadlines import to_ist_text
from app.pipeline import import_files
from app.state import current_tasks


def show(db):
    print("\nTASKS")
    for t in current_tasks(db):
        when = to_ist_text(store.from_utc_text(t["deadline_utc"])) if t["deadline_utc"] else "no deadline stated"
        print(f"  {when:<28} {t['company']} | {t['role'] or 'role not stated'} | {t['event']}")
        print(f"  {'':<28} \"{' '.join((t['quote'] or '').split())}\"")
        if t["warning"]:
            print(f"  {'':<28} ! {t['warning']}")
    print("\nREVIEW QUEUE")
    for r in store.open_reviews(db):
        print(f"  {r['subject']}  ->  {r['reason']}")


def main(args):
    if not args or args[0] not in ("import", "list"):
        raise SystemExit(__doc__)
    settings = config.load()
    db = store.connect(settings.db_path)
    if args[0] == "import":
        paths = [p for a in args[1:] for p in (sorted(Path(a).glob("*.eml")) if Path(a).is_dir() else [Path(a)])]
        result = import_files(db, config.make_extractor(settings.mode, settings.extractor_name),
                              [(p.name, p.read_bytes()) for p in paths])
        print(f"Added {result['added']}, already had {result['repeats']}, unreadable {result['unreadable']}")
    show(db)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])

"""Runs plain SQL once each: core migrations, then every feature's backend/db/migrations/*.sql (required features
first), then every backend/db/seed.sql. Applied files are recorded in the schema_migrations table."""
import json
import os
import sys
from pathlib import Path

import psycopg

sys.path.insert(0, ".")
from app.backend import env  # noqa: F401,E402


def features():
    manifests = {p.parent.name: json.loads(p.read_text()) for p in sorted(Path("features").glob("*/manifest.json"))}
    ordered, seen = [], set()

    def visit(name):
        if name in seen or name not in manifests:
            return
        seen.add(name)
        manifest = manifests[name]
        for need in [*manifest["requires"], *([manifest["replaces"]] if manifest.get("replaces") else [])]:
            visit(need)
        ordered.append(name)

    for name in manifests:
        visit(name)
    return ordered


modules = [("core", Path("core")), *[(name, Path("features") / name) for name in features()]]
files = []
for name, folder in modules:
    files += [(f"{name}/{f.stem}", f) for f in sorted((folder / "backend/db/migrations").glob("*.sql"))]
    if name == "core" and (folder / "backend/db/seed.sql").is_file():
        files.append(("core/seed", folder / "backend/db/seed.sql"))
files += [(f"{name}/seed", folder / "backend/db/seed.sql") for name, folder in modules[1:]
          if (folder / "backend/db/seed.sql").is_file()]

url = os.environ.get("DATABASE_URL", "postgres://postgres:postgres@localhost:5432/app")
with psycopg.connect(url, autocommit=True, client_encoding="utf8") as db:
    # A second run waits here until the first finishes. Released when the connection closes.
    db.execute("select pg_advisory_lock(hashtext('migrate'))")
    db.execute("create table if not exists schema_migrations (id text primary key, applied_at timestamptz not null default now())")
    applied = {row[0] for row in db.execute("select id from schema_migrations")}
    count = 0
    for key, file in files:
        if key in applied:
            continue
        try:
            with db.transaction():
                db.execute(file.read_text())
                db.execute("insert into schema_migrations (id) values (%s)", [key])
        except psycopg.Error as error:
            sys.exit(f"{key} failed: {error}")
        print(f"applied {key}")
        count += 1
    print(f"Done: {count} applied." if count else "Up to date.")

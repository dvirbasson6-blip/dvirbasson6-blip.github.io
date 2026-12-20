"""CLI: python -m coachbot <command>"""
from __future__ import annotations

import argparse
import csv
import json
import sys

from .db import ROOT, connect, now


def main(argv=None):
    ap = argparse.ArgumentParser(prog="coachbot", description="ARETE coaching knowledge bot")
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("discover", help="build/refresh the catalog")
    d.add_argument("--coach", nargs="*"); d.add_argument("--source", nargs="*", choices=["youtube", "feeds", "research", "web"])
    d.add_argument("--limit", type=int, help="max items per source (pilot). Omit for full pagination")

    e = sub.add_parser("estimate", help="items/time/cost before processing")
    e.add_argument("--coach", nargs="*")

    p = sub.add_parser("process", help="fetch transcripts/text and index")
    p.add_argument("--coach", nargs="*"); p.add_argument("--limit", type=int); p.add_argument("--yes", action="store_true", help="skip confirmation")
    p.add_argument("--include-weak", action="store_true", help="also process 'mentioned' items")

    sub.add_parser("reclassify", help="re-apply attribution rules to the existing catalog (after rule/config changes)")
    sub.add_parser("refresh", help="discover (all sources) + process new items")
    r = sub.add_parser("report", help="coverage report (markdown)"); r.add_argument("--out", default=str(ROOT / "reports/coverage.md"))

    i = sub.add_parser("import-file", help="manually import a transcript/article/PDF you are allowed to use")
    i.add_argument("path"); i.add_argument("--coach", required=True); i.add_argument("--url", required=True)
    i.add_argument("--title"); i.add_argument("--type", default="manual"); i.add_argument("--date")
    i.add_argument("--attribution", default="primary_author", choices=["primary_author", "brand_channel", "guest", "appears", "secondary"])

    l = sub.add_parser("import-links", help="CSV: coach,url,title,source_type,published_at,platform,note")
    l.add_argument("csv")

    a = sub.add_parser("ask", help="ask from the terminal"); a.add_argument("q"); a.add_argument("--coach", nargs="*"); a.add_argument("--llm", action="store_true"); a.add_argument("--json", action="store_true")
    cb = sub.add_parser("cabinet", help="ask the coaches cabinet (round table over all profiles)")
    cb.add_argument("q"); cb.add_argument("--member", nargs="*"); cb.add_argument("--llm", action="store_true"); cb.add_argument("--json", action="store_true")
    cb.add_argument("--table", choices=["coaches", "physio", "all"], default="coaches", help="coaches (default), physio, or all = both circles")
    ph = sub.add_parser("physio", help="ask the physio table (same as: cabinet --table physio)")
    ph.add_argument("q"); ph.add_argument("--member", nargs="*"); ph.add_argument("--llm", action="store_true"); ph.add_argument("--json", action="store_true")
    ph.add_argument("--with-coaches", action="store_true", help="ask both circles (= cabinet --table all)")
    sub.add_parser("import-library", help="index the books listed in config/library.json (files in data/library/)")
    sub.add_parser("cabinet-lint", help="check every profile: sources on every bullet, labelled applications, empty sections")
    s = sub.add_parser("serve", help="open the chat UI"); s.add_argument("--port", type=int, default=8765); s.add_argument("--host", default="127.0.0.1")
    pl = sub.add_parser("pilot", help="small real run: discover a batch for all coaches, process, report")
    pl.add_argument("--limit", type=int, default=None)

    args = ap.parse_args(argv)
    con = connect()

    if args.cmd == "discover":
        from .discover import run
        run(con, args.coach, args.source, args.limit)
    elif args.cmd == "estimate":
        from .process import estimate
        print(json.dumps(estimate(con), ensure_ascii=False, indent=2))
    elif args.cmd == "process":
        from .process import estimate, run
        est = estimate(con)
        print(f"Estimate: {est['items']} items · ~{est['est_minutes']:.0f} min · ~{est['video_hours']:.1f} video hours · paid: ${est['paid_usd']:.2f}")
        if not args.yes and est["items"] > 50 and sys.stdin.isatty():
            if input("Continue? [y/N] ").strip().lower() != "y":
                return
        print(run(con, args.coach, args.limit, args.include_weak))
    elif args.cmd == "reclassify":
        from .attribution import classify_youtube
        from .config import coach as get_coach
        changed = 0
        for it in con.execute("SELECT * FROM items WHERE platform='youtube' AND COALESCE(found_via,'') NOT LIKE '%manual_import%'").fetchall():
            attr, ev, flags = classify_youtube({"title": it["title"], "channel_id": it["publisher_id"], "channel": it["publisher"]}, get_coach(it["coach"]))
            old = set(json.loads(it["flags"] or "[]")) - {"speaker_unverified", "multi_speaker"}
            nf = json.dumps(sorted(old | set(flags)))
            if attr != it["attribution"] or nf != it["flags"]:
                con.execute("UPDATE items SET attribution=?, attribution_evidence=?, flags=? WHERE id=?", (attr, ev, nf, it["id"]))
                changed += 1
        con.commit(); print(f"reclassified {changed} items")
    elif args.cmd == "refresh":
        from .discover import run as drun
        from .process import run as prun
        drun(con); print(prun(con))
    elif args.cmd == "report":
        from .report import coverage
        md = coverage(con)
        from pathlib import Path
        Path(args.out).write_text(md, encoding="utf-8"); print(f"wrote {args.out}")
    elif args.cmd == "import-file":
        from .process import import_file
        iid = import_file(con, args.path, args.coach, args.url, args.title, args.type, args.date, args.attribution)
        print(f"imported item {iid}")
    elif args.cmd == "import-links":
        from .db import upsert_item
        n = 0
        with open(args.csv, encoding="utf-8") as f:
            for row in csv.DictReader(f):
                upsert_item(con, item_key=f"url:{row['url']}", coach=row["coach"], title=row.get("title"), canonical_url=row["url"],
                            platform=row.get("platform") or "web", source_type=row.get("source_type") or "article",
                            published_at=row.get("published_at") or None, attribution="unverified",
                            attribution_evidence=row.get("note") or "imported link. Byline not checked yet", found_via="import-links", last_checked=now())
                n += 1
        con.commit(); print(f"imported {n} links")
    elif args.cmd == "ask":
        from .answer import answer
        res = answer(con, args.q, args.coach, use_llm=args.llm or None)
        if args.json:
            for s in res["sources"]:
                s.pop("text", None)
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(res["answer_md"])
    elif args.cmd in ("cabinet", "physio"):
        from .cabinet import ask_cabinet
        table = args.table if args.cmd == "cabinet" else ("all" if args.with_coaches else "physio")
        res = ask_cabinet(con, args.q, args.member, use_llm=args.llm or None, table=table)
        print(json.dumps(res, ensure_ascii=False, indent=2) if args.json else res["answer_md"])
    elif args.cmd == "import-library":
        from .library import import_all
        print(json.dumps(import_all(con), ensure_ascii=False, indent=2))
    elif args.cmd == "cabinet-lint":
        from .cabinet import lint, profiles
        bad = 0
        for pid, p in profiles().items():
            probs = lint(p)
            bad += bool(probs)
            print(f"{pid:12} {len(p.bullets):3} bullets · {len({u for b in p.bullets for u in b.urls}):3} sources · empty: {len(p.empty_sections)}"
                  + (f"  ⚠ {'; '.join(probs)}" if probs else "  ✓"))
        print(f"{len(profiles())} profiles, {bad} with problems")
    elif args.cmd == "serve":
        from .server import serve
        serve(args.host, args.port)
    elif args.cmd == "pilot":
        from .config import settings
        from .discover import run as drun
        from .process import run as prun
        from .report import coverage
        n = args.limit or settings()["discovery"]["pilot_items_per_source"]
        drun(con, limit=n)
        print(prun(con, limit=n * 5))
        (ROOT / "reports/coverage.md").write_text(coverage(con), encoding="utf-8")
        print("report: reports/coverage.md")


if __name__ == "__main__":
    main()

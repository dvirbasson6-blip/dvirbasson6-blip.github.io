"""Local chat server (stdlib only). Binds to 127.0.0.1 by default."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .answer import ATTR_HE, EVID_HE, answer
from .config import coaches
from .db import connect
from .report import coverage

STATIC = Path(__file__).parent / "static"


class H(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        b = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def log_message(self, *a):
        pass

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            return self._send(200, (STATIC / "index.html").read_bytes(), "text/html; charset=utf-8")
        if u.path == "/api/coaches":
            return self._send(200, [{"id": c["id"], "name": c["name"], "name_he": c["name_he"]} for c in coaches()])
        if u.path == "/api/report":
            return self._send(200, {"markdown": coverage(connect())})
        if u.path.startswith("/api/item/"):
            con = connect()
            iid = int(u.path.rsplit("/", 1)[1])
            it = con.execute("SELECT * FROM items WHERE id=?", (iid,)).fetchone()
            if not it:
                return self._send(404, {"error": "not found"})
            d = dict(it)
            d["attribution_he"] = ATTR_HE.get(d["attribution"], d["attribution"])
            d["chunks"] = [dict(c) | {"evidence_he": EVID_HE.get(c["evidence_type"])} for c in
                           con.execute("SELECT seq,start_sec,end_sec,locator,text,evidence_type,tags FROM chunks WHERE item_id=? ORDER BY seq LIMIT 400", (iid,))]
            return self._send(200, d)
        if u.path == "/api/cabinet/members":
            from .cabinet import members
            return self._send(200, members())
        if u.path.startswith("/api/cabinet/profile/"):
            from .cabinet import _b, lint, profiles
            pid = u.path.rsplit("/", 1)[1]
            p = profiles().get(pid)
            if not p:
                return self._send(404, {"error": "no profile"})
            return self._send(200, {"id": p.id, "name": p.name, "name_he": p.name_he, "seat": p.seat, "seat_he": p.seat_he,
                                    "sections": [{"title": k, "bullets": [_b(b) for b in v]} for k, v in p.sections().items()],
                                    "empty_sections": p.empty_sections, "lint": lint(p)})
        if u.path == "/api/catalog":
            qs = parse_qs(u.query)
            con = connect()
            args, w = [], "1=1"
            if qs.get("coach"):
                w += " AND coach=?"; args.append(qs["coach"][0])
            rows = con.execute(f"SELECT id,coach,title,publisher,published_at,source_type,attribution,access_status,process_status,canonical_url FROM items WHERE {w} ORDER BY published_at DESC LIMIT 500", args)
            return self._send(200, [dict(r) for r in rows])
        self._send(404, {"error": "not found"})

    def do_POST(self):
        path = urlparse(self.path).path
        if path not in ("/api/ask", "/api/cabinet"):
            return self._send(404, {"error": "not found"})
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        q = (body.get("q") or "").strip()
        if not q:
            return self._send(400, {"error": "empty question"})
        if path == "/api/cabinet":
            from .cabinet import ask_cabinet
            table = body.get("table") if body.get("table") in ("coaches", "physio", "all") else "coaches"
            return self._send(200, ask_cabinet(connect(), q, member_ids=body.get("members") or None, use_llm=body.get("llm"), table=table))
        res = answer(connect(), q, coach_ids=body.get("coaches") or None, use_llm=body.get("llm"),
                     source_types=body.get("types") or None, date_from=body.get("from") or None, date_to=body.get("to") or None)
        for s in res["sources"]:
            s.pop("text", None)
        self._send(200, res)


def serve(host="127.0.0.1", port=8765):
    print(f"ARETE CoachBot: http://{host}:{port}")
    ThreadingHTTPServer((host, port), H).serve_forever()

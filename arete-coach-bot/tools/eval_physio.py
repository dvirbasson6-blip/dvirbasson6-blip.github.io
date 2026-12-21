"""Regression check for the physio table: run fixed questions, print who answers and whether key sources show up.

Run:  .venv/Scripts/python tools/eval_physio.py   (no LLM, no cost)
Each case: question, table, min members answering, and source substrings at least one of which must appear
in the answer (member positions or library/primary excerpts). Questions are generic, not anyone's case.
"""
import sys, re
sys.path.insert(0, '.')
from coachbot.db import connect
from coachbot.cabinet import ask_cabinet, cabinet_md

CASES = [
    ("קרע בלברום בירך, דדליפט כואב, אילו שרירים לחזק", "physio", 5, ["PMC4399382", "youtube.com"]),
    ("FAI ניתוח או טיפול שמרני", "physio", 3, ["PMC7677471", "PMC10176100", "PMC11882802"]),
    ("כאב במפשעה אצל ספורטאי", "physio", 2, ["weir", "PMC", "Doha"]),
    ("ליגמנטום טרס", "physio", 1, ["PMC"]),
    ("שרוול מסובב ניתוח או תרגילים", "physio", 2, ["PMC"]),
    ("דיסקינזיס של השכמה", "physio", 1, ["PMC"]),
    ("פריקת כתף חוזרת אצל ספורטאי", "physio", 1, ["PMC"]),
    ("התלקחות של כאב כרוני ופחד מתנועה", "physio", 1, ["greglehman"]),
    ("ולגוס בברך בסקוואט", "physio", 2, ["instagram.com/adammeakins"]),
    ("Mulligan מוביליזציה לפני אימון", "physio", 2, ["youtube.com"]),
    ("ברייסינג וחגורה בסקוואט", "physio", 3, ["youtube.com"]),
    ("hip airplane", "physio", 1, ["youtube.com"]),
    ("כאב מותר כשמתאמנים עם כאב בירך, ואיך מעלים עומס", "physio", 2, ["SXI4o5Z-FgU"]),
    ("חזרה לספורט אחרי ארתרוסקופיה בירך", "physio", 2, ["jJ4M-W2-rEE", "SXI4o5Z-FgU"]),
    ("כמה סטים בשבוע לשריר", "coaches", 3, ["youtube.com", "http"]),
    ("כאב בירך בסקוואט עמוק", "all", 4, ["youtube.com"]),
]

def main():
    con = connect(); fails = 0
    for q, table, need, srcs in CASES:
        r = ask_cabinet(con, q, use_llm=False, table=table)
        md = cabinet_md(r) if not r.get("answer_md") else r["answer_md"]
        n = len(r["answered"]) + len(r["partial"])
        hit = [s for s in srcs if s.lower() in md.lower()]
        ok = n >= need and bool(hit)
        fails += not ok
        print(f"{'OK ' if ok else 'BAD'} [{table:7}] {n:2} address (need {need}) | src {'✓' if hit else '✗ ' + '/'.join(srcs)} | {q}")
    print(f"\n{len(CASES) - fails}/{len(CASES)} passed")
    return fails

if __name__ == "__main__":
    sys.exit(1 if main() else 0)

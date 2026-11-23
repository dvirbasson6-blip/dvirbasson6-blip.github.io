"""Turn raw chunks into tagged knowledge units.

Rule-based on purpose: every tag can be traced to words in the source. Quantities are only extracted
when the literal number appears in the chunk. Nothing is inferred.
"""
from __future__ import annotations

import re

TOPICS = {
    "frequency": r"\bfrequen\w*|\btimes (a|per) week|\bx ?/ ?week|\bper week\b",
    "volume": r"\bvolume\b|\bsets per (week|muscle)|\bweekly sets|\bhard sets",
    "intensity_load": r"\bintensity\b|\b\d{2,3} ?% ?(of )?(1rm|one rep max|max)|\bheav(y|ier) (weight|load)s?",
    "proximity_to_failure": r"\bfailure\b|\brir\b|\breps? in reserve|\brpe\b",
    "rep_range": r"\brep ranges?\b|\b\d{1,2} ?(-|to) ?\d{1,2} reps\b",
    "progression": r"\bprogress(ion|ive overload)|\badd(ing)? weight|\bdeload",
    "rest": r"\brest (periods?|intervals?|between sets)|\bseconds of rest|\bminutes? rest",
    "technique": r"\bsetup\b|\bset up\b|\bset-up\b|\bstance\b|\bgrip\b|\bbrace\b|\bbracing\b|\bcue\w*|\btechnique\b|\bbar path\b|\blockout\b",
    "fst7_fascia": r"\bfst-?7\b|\bfascia\w*|\bpump\b",
    "recovery_fatigue": r"\brecover\w*|\bfatigue\b|\bsoreness\b|\bsleep\b",
    "concurrent_training": r"\bconcurrent\b|\binterference\b|\bendurance\b|\bconditioning\b|\bsport\b|\bfighter|\bmma\b|\bsparring",
    "nutrition_protein": r"\bprotein\b",
    "nutrition_carbs": r"\bcarb\w*|\bglycogen\b|\bstarch\w*",
    "nutrition_fats": r"\bfats?\b(?! loss)|\bomega",
    "calories_energy": r"\bcalori\w*|\bdeficit\b|\bsurplus\b|\bmaintenance\b|\bbmr\b|\bmetabolic rate",
    "contest_prep": r"\bcontest\b|\bprep\b|\bpeak week|\bstage\b|\bshow day|\bcompetition",
    "supplements": r"\bsupplement\w*|\bcreatine\b|\bcaffeine\b|\bpre-?workout",
    "peds": r"\bsteroid\w*|\bped'?s\b|\benhanced\b|\btrt\b|\binsulin\b",
}
EXERCISES = {
    "deadlift": r"\bdead ?lifts?\b", "squat": r"\bsquats?\b", "bench_press": r"\bbench(ing)?( press)?\b",
    "overhead_press": r"\b(overhead|military|shoulder) press", "row": r"\brows?\b|\browing\b",
    "pullup": r"\bpull-?ups?\b|\bchin-?ups?\b", "leg_press": r"\bleg press", "rdl": r"\brdls?\b|\bromanian",
}
PHASES = {"off_season": r"\boff-?season\b|\bbulk\w*|\bimprovement season",
          "prep": r"\bprep\b|\bcut(ting)?\b|\bdiet(ing)? down",
          "peak_week": r"\bpeak week|\bshow day|\bcarb[- ]?(up|load)", "general": r""}
LEVELS = {"beginner": r"\bbeginners?\b|\bnovices?\b|\bnew lifters?", "intermediate": r"\bintermediates?\b",
          "advanced": r"\badvanced\b|\belite\b|\bpros?\b|\bolympia\b"}
POPULATION = {"enhanced": r"\benhanced\b|\bon gear\b|\bsteroid", "natural": r"\bnatural\b|\bnatty\b|\bdrug-?free",
              "athlete_other_sport": r"\bathletes?\b|\bfighters?\b|\bmma\b"}

QTY = [
    ("sets_x_reps", r"\b\d{1,2} ?(x|sets of) ?\d{1,2}\b"),
    ("percent_1rm", r"\b\d{2,3} ?%"),
    ("rpe_rir", r"\b(rpe|rir) ?\d+(\.\d)?|\b\d ?reps? in reserve"),
    ("per_week", r"\b\d ?(x|times) (a|per) week|\b(once|twice|three times) (a|per) week"),
    ("grams", r"\b\d+(\.\d+)? ?(g|grams?)( of)? (protein|carbs?|carbohydrates?|fats?)|\b\d(\.\d)? ?g ?/ ?kg"),
    ("calories", r"\b\d{3,4} ?(k?cal|calories)"),
]

EVIDENCE = [
    ("research", r"\bstud(y|ies)\b|\bmeta-?analys\w*|\bresearch(ers)?\b|\bjournal\b|\bdoi\b|\brandomi[sz]ed"),
    ("marketing", r"\buse (my )?code\b|\bdiscount\b|\bsponsor\w*|\blink in (the )?(bio|description)|\bpromo\b"),
    ("personal_experience", r"\bwhen i (was|competed|trained)|\bi used to\b|\bmy (own )?(experience|prep)|\bback when i"),
    ("demonstration", r"\bwatch (how|this)|\bas you can see|\blike this\b|\bright here\b|\bnext set\b"),
    ("recommendation", r"\byou should\b|\bi recommend|\bi'd suggest|\bmy advice|\bthe best way\b|\byou want to\b|\bdo (this|these)\b"),
]


def _hits(table: dict, text: str) -> list[str]:
    return [k for k, rx in table.items() if rx and re.search(rx, text, re.I)]


def tag(text: str) -> tuple[dict, str]:
    t = text or ""
    tags = {
        "topics": _hits(TOPICS, t),
        "exercises": _hits(EXERCISES, t),
        "phase": _hits({k: v for k, v in PHASES.items() if v}, t),
        "level": _hits(LEVELS, t),
        "population": _hits(POPULATION, t),
        "quantities": sorted({m.group(0) for _, rx in QTY for m in re.finditer(rx, t, re.I)})[:12],
    }
    ev = next((name for name, rx in EVIDENCE if re.search(rx, t, re.I)), "discussion")
    return tags, ev

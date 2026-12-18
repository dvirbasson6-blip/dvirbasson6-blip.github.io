# Plan: LimiBJJ knowledge base

## Goal
Turn every long-form video on youtube.com/@limibjj into notes that make the reader
a better grappler and a better MMA coach. **No nuance may be lost.** The notes are
written to be read mainly by Claude, which will answer questions from them: short by
default, with full depth on request.

## Scope
- Include: `/videos` (~275, ~81.5 h, including ~53 "1(800)BJJ-HELP" podcast episodes) and `/streams` (3).
- Exclude: all Shorts.

## Principle: extract, don't summarize
Summaries throw away exactly the details that matter (grip, angle, timing, the
"most people do X, the real key is Y" line). Each video gets a **detailed extraction**
whose length follows how dense the video is. It has a short layer on top for quick use.

## Pipeline

### 1. Download captions only (free, local)
Tools: `yt-dlp`, `ffmpeg` (Windows: `winget install yt-dlp` / `winget install Gyan.FFmpeg`).
```
yt-dlp --skip-download --write-subs --write-auto-subs --sub-langs "en,en-orig" --sub-format vtt --sleep-requests 1 --sleep-subtitles 3 --download-archive archive.txt -o "raw/%(upload_date)s_%(id)s.%(ext)s" "https://www.youtube.com/@limibjj/videos" "https://www.youtube.com/@limibjj/streams"
```
Also save metadata (id, date, title, duration, URL) to `videos.csv`.
If YouTube blocks it, add `--cookies-from-browser firefox`. List the videos that have
no captions; do not transcribe them yet.

### 2. Clean (script, no LLM)
- Remove the rolling duplicate lines in auto captions and the inline timing tags.
- Keep one timestamp about every 30 s, as `[mm:ss]`.
- Output: `clean/<date>_<id>.txt`. Expect about 50% less text with no words lost.

### 3. Fix terms
Build `glossary.md`: names and techniques that auto captions mishear (for example
Jaworski, K-guard, kimura, ashi garami). Apply the corrections to the clean files and
log every fix.

### 4. Extract (subagents; Sonnet-class model, not the cheapest)
One subagent handles a batch of about 5 to 8 videos. The raw text never enters the
main session's context. Each video becomes `notes/<date>_<id>.md`:

```
# <Title>
date · duration · URL · type (technical / conceptual / podcast-Q&A / live)

## TL;DR            (3-6 bullets: what to take away and apply)
## Core thesis      (what he argues and why)
## Techniques       (step by step: grips, angles, weight, timing, opponent reactions,
                     branches; [mm:ss] on every step)
## Key details      (the small "most people miss this" points, kept as VERBATIM quotes
                     with [mm:ss])
## Mental models    (principles that carry over to other positions)
## Common mistakes → fixes
## Drills & training methods
## Coaching layer   (cues to say to a student, how to teach it, how to progress it)
## MMA transfer     (what changes with strikes and the cage, and what does not carry over)
## Watch this       (moments the captions can't explain: "put your hand here" and
                     similar, each with [mm:ss] and a screenshot link)
## Tags
```

Rules:
- Never invent a detail the transcript doesn't support. If something is unclear, say so and link the timestamp.
- Podcast and live episodes: one block per listener question, with the full answer, using the same sections inside each block.
- Opinion changes: no special tracking. Every note carries its upload date. Record a change only when he explicitly says "I used to teach X, now I teach Y".

### 5. Screenshots for "Watch this" moments
For each flagged timestamp (at most about 4 per video), download only that moment and grab one frame:
```
yt-dlp --download-sections "*MM:SS-MM:SS+2" -f "bv[height<=720]" -o tmp.mp4 <URL>
ffmpeg -ss 1 -i tmp.mp4 -frames:v 1 shots/<id>_<mmss>.jpg
```
Link the images from the note; do not embed them, so that a read stays cheap.

### 6. Synthesis
- `INDEX.md`: one line per video (date, title, type, 1-line takeaway, tags, link to its note).
- `topics/<topic>.md`: one file per position or concept (for example dogfight, back control,
  hand fighting, wrestling for BJJ). Concise principles first, then details, each with a
  link back to `notes/...#section` and the `[mm:ss]` in the video.
- `coaching/cues.md`, `coaching/drills.md`, `coaching/mma-transfer.md`.

Reading order for Claude: INDEX → topic file → the specific video note → the screenshot.
A short answer comes from the upper layers; depth comes from the lower ones.

## Gate: pilot before the full run
Run steps 1-5 on 5 varied videos (2 technical, 1 conceptual, 1 podcast, 1 older video),
then **stop** for review. The user watches one of them and compares it with its note.
Fix the template, then run the rest in batches. Resume through `archive.txt` and skip
notes that already exist.

## Storage
Keep everything in a private location (a local folder or a private repository).
The captions and notes come from someone else's content: do not put them in the public
github.io site.

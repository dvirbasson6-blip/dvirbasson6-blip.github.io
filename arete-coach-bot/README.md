# ARETE CoachBot: בוט ידע וקבינט מאמני כוח, פיתוח גוף, תזונה וכושר ללחימה

כלי מחקר מקומי: מאתר תוכן של John Meadows, Hany Rambod, Chris Aceto, Ed Coan ו־Greg Nuckols, מקטלג אותו עם ייחוס מאומת, מעבד תמלילים וטקסטים, ועונה בעברית מתוך המקורות, עם קישור ומיקום מדויק (חותמת זמן, סעיף או DOI).

## התקנה (פעם אחת, על המחשב שלך)

```bash
cd arete-coach-bot
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # רק אם תפעיל סינתזה עם Claude
```

## הרצה

| מטרה | פקודה |
|---|---|
| הרצת ניסיון (אצוות קטנה לכל המאמנים, עיבוד ודוח) | `python -m coachbot pilot --limit 15` |
| גילוי מלא (דפדוף מלא בערוצים, פיד, מחקר, אתרים) | `python -m coachbot discover` |
| גילוי למאמן או מקור מסוים | `python -m coachbot discover --coach coan --source youtube` |
| אומדן כמות, זמן ועלות לפני עיבוד | `python -m coachbot estimate` |
| עיבוד (מבקש אישור מעל 50 פריטים) | `python -m coachbot process --limit 100` |
| רענון (גילוי ועיבוד של מה שחדש בלבד) | `python -m coachbot refresh` |
| החלה מחדש של כללי ייחוס אחרי שינוי בקונפיג | `python -m coachbot reclassify` |
| דוח כיסוי | `python -m coachbot report` ← `reports/coverage.md` |
| ייבוא ידני של תמליל, מאמר או PDF | `python -m coachbot import-file talk.vtt --coach coan --url "https://youtu.be/..." --date 2019-05-01` |
| ייבוא קישורים (CSV) | `python -m coachbot import-links links.csv` (עמודות: `coach,url,title,source_type,published_at,platform,note`) |
| שאלה מהטרמינל | `python -m coachbot ask "מה נוקולס כתב על תדירות אימוני כוח?"` |
| פתיחת הצ׳אט | `python -m coachbot serve` ← http://127.0.0.1:8765 |
| בדיקות | `python -m unittest discover -s tests -v` |

**רענון מתוזמן:** הוסף ל־cron (או ל־Task Scheduler ב־Windows) שורה כמו `0 4 * * 0 cd /path/arete-coach-bot && .venv/bin/python -m coachbot refresh`.

## איך זה עובד

1. **גילוי:** ערוצי YouTube מאומתים (וידאו, Shorts, שידורים, פלייליסטים), חיפוש YouTube לכל מאמן (הופעות אורח), RSS ופודקאסטים, PubMed ו־Crossref (למחקרים של נוקולס), ועמודי מחבר באתרים. כל פריט נשמר בקטלוג עם סטטוס גישה וסטטוס עיבוד. פריט חסום נרשם עם הסיבה ולא נעלם.
2. **ייחוס:** כל פריט מקבל רמת ייחוס: `primary_author` (ערוץ או כותב מאומת), `brand_channel` (מותג או תוכנית משותפת, דורש זיהוי דובר), `guest`, `appears`, `secondary` (צד שלישי שמסביר את השיטה), `mentioned` (רק מוזכר; **לא משמש לתשובות**), `rejected` (זהות שקרית). הכללים ב־`coachbot/attribution.py` והראיות ב־`config/coaches.json`.
3. **עיבוד:** כתוביות YouTube (ידניות או אוטומטיות) עם חותמות זמן, וטקסט מאמרים לפי כותרות משנה. המקטעים מתויגים לנושאים, תרגילים, שלב הכנה, רמת מתאמן, אוכלוסייה (טבעי או משופר), כמויות (רק אם מופיעות מילולית בטקסט), וסוג ראיה (מחקר, המלצה, ניסיון אישי, הדגמה או שיווק).
4. **כפילויות:** מזהה פלטפורמה, וזהות תוכן (hash). כותרת זהה מסומנת רק כ"העלאה חוזרת אפשרית", כי סדרות כמו Part 1 ו־Part 2 או Q&A חוזרים הן פריטים שונים.
5. **תשובה:** חיפוש FTS5 עם הרחבת מונחים מעברית לאנגלית (`config/glossary.json`) וזיהוי מאמן מהשאלה. בברירת מחדל התשובה היא **חילוץ** (חינם): תשובה ישירה וקטעים מצוטטים לפי מאמן. **סינתזה** עם Claude היא אופציונלית: כבויה כברירת מחדל, ומוגבלת בתקציב חודשי. כל הפניה `[S#]` נבדקת מול הקטעים שנשלחו, והפניות לא קיימות מוסרות.

## קבינט המאמנים
בממשק יש לשונית **קבינט המאמנים**: שולחן עגול של כל המאמנים במאגר. שואלים שאלה אחת, וכל חבר מוצג לפי המקורות שלו, עם קישור לכל נקודה.
- **פרופיל** לכל חבר נמצא ב־`profiles/<id>.md`. זה תקציר מחקרי של חומר פומבי (מקור משני), לא דברי המאמן עצמו. כל נקודה נושאת `[מקור: url]`.
- הסעיף **רלוונטיות ל-MMA** הוא יישום של Claude, ומסומן ככזה. הוא לא המלצת המאמן.
- **דבר רק איתו**: בוחר חבר אחד ושואל רק אותו.
- **סינתזה** (אופציונלי, בתשלום לפי תקציב): הסכמות, מחלוקות ולמה, שאלות שהקבינט היה מעלה, ויישום עבורך.
- כשיש תמלילים מעובדים של אותם מאמנים, הם מופיעים מתחת לפרופילים כמקורות ראשוניים.
- **חברים שהוצאו** (ישראטל, נורטון) שמורים תחת `removed` ב־`config/coaches.json` וב־`profiles/_removed/`. שום דבר לא נמחק. כדי להחזיר: להעביר את הרשומה בחזרה ל־`coaches` ואת הקובץ ל־`profiles/`.
- **ממתינים להחלטה** (Reid Reale): ב־`pending` וב־`profiles/_pending/`.

## הספרייה שלך (ספרים מהדרייב)
הספרים מהתיקייה "ספרים" בדרייב רשומים ב־`config/library.json` (כותרת, מחבר, קישור לדרייב). **הטקסט עצמו נשמר רק ב־`data/library/`, שלא עולה ל־git**, כי הריפו הזה ציבורי.
- כל ציטוט מקושר לספר בדרייב, ובספרים עם מספרי עמודים ישירות לעמוד (`#page=N`).
- ספר שאינו של חבר קבינט מוצג תחת "מהספרייה שלך" עם שם המחבר, ולא מיוחס לאף מאמן.
- על מחשב חדש: להוריד את הקבצים מהדרייב לתוך `data/library/` בשמות שב־`library.json`, ואז `python -m coachbot import-library`.

```
python -m coachbot cabinet "כמה סטים בשבוע לשריר כשיש 3 אימוני MMA?"
python -m coachbot cabinet "איך לחתוך משקל לקרב?" --member aragon helms norton
python -m coachbot cabinet-lint     # בקרת איכות: מקור לכל נקודה, יישומים מסומנים
```

## הפעלת סינתזה עם Claude (בתשלום)

ב־`config/settings.json`: `"llm": {"enabled": true, "monthly_budget_usd": 10}`, ובקובץ `.env`: `ANTHROPIC_API_KEY=...`.
המודל: `claude-opus-5-5` ($4/$20 למיליון טוקנים). שאלה טיפוסית עם 14 קטעים עולה בערך 3–8 סנט. אם התקציב החודשי נגמר, הכלי חוזר אוטומטית למצב חילוץ.

## פרופיל אישי

מלא את `user_profile` ב־`config/settings.json`: אימוני MMA בשבוע, ימי ספרינג, ימי כוח, ציוד ומטרה. כל עוד חסרים פרטים, שאלות על שילוב עם MMA יחזירו שאלות ממוקדות במקום המלצה.

## מגבלות ידועות (ביושר)

- **YouTube חוסם תמלילים מכתובות IP של שרתי ענן** ("Sign in to confirm you're not a bot"). מהמחשב הביתי זה עובד בדרך כלל. הכלי לא עוקף את החסימה.
- **Instagram, Facebook, TikTok ו־X** לא נסרקים אוטומטית (אין גישה ציבורית בלי התחברות, ותנאי השימוש אוסרים גריפה). אפשר לייבא ידנית.
- **ניתוח ויזואלי של הדגמות** (זיהוי תרגיל או סטים מתוך הווידאו) לא מומש. מה שנאמר מתועד, מה שרק נראה לא.
- **זיהוי דוברים** בפודקאסטים משותפים לא אוטומטי. פריטים כאלה מסומנים "דובר לא אומת".
- **חיפוש סמנטי** (embeddings) לא מופעל. במקומו יש מילון הרחבה מעברית לאנגלית, שאפשר להרחיב.
- **בדיקת ההפניות** בודקת שכל הפניה קיימת, לא שהקטע באמת תומך בטענה. לכן תמיד יש קישור לפתיחת המקור.
- **מחקרים**: רק מטא־דאטה ו־DOI. טקסט מלא רק בגישה פתוחה.

## אבטחה ופרטיות

- `data/` (מאגר ותמלילים) ו־`.env` לא נשמרים ב־git.
- **שים לב:** ה־repo הזה הוא אתר GitHub Pages ציבורי. הקוד והדוח (שמכילים רק קישורים ציבוריים) יהיו גלויים. מומלץ להעביר את התיקייה ל־repo פרטי.
- טקסט מהמקורות מטופל כנתונים בלבד. הוראות שמופיעות בתוכו לא מבוצעות.

### Grouped answers and the source rule (Dvir, 2026-12-15)
- Cabinet answers are grouped by school (`config/cabinet.json`): research, strength coaches, hypertrophy/bodybuilding, nutrition and weight cuts, martial arts and fight conditioning. A member shows once, under their main group; "גם:" lists any other groups they belong to.
- Extractive mode shows each group's positions with a source for every point. Agreement and disagreement *between* groups are written only in synthesis mode (LLM), because finding consensus needs comprehension and the matching engine has none.
- Book citations name the title, chapter (only when found in the text) and page or approximate segment, with a Drive link to the page. A chapter is never invented: a chunk with no chapter heading shows no chapter.
- Library (Dvir, 2026-12-15): Ultimate MMA Conditioning (Jamieson), Science and Practice of Strength Training (Zatsiorsky), Basics of Strength and Conditioning Manual, Children Moving, The Art of Mental Training. Books he removed are listed under `removed` in `config/library.json`, and `import-library` deletes their passages from the index. The Drive files are not touched.

## שולחן פיזיו (נוסף ב-20.12.2026)
מעגל נפרד של פיזיותרפיסטים, בנוי כמו קבינט המאמנים: פרופיל עברי לכל חבר ב-`profiles/<id>.md`, מקור לכל נקודה, וייחוס מאומת (ערוצים ואתרים של החבר עצמו; ההסמכות נבדקו ונרשמו תחת `credentials_verified` ב-`config/coaches.json`).
- **חברים:** Aaron Horschig (Squat University), Mike Reinold, Kelly Starrett (The Ready State), John Rusin, Adam Meakins (The Sports Physio).
- **מקור קליני:** מדריכי VALD מהספרייה (בעיקר Hip and Groin). השולחן מצטט רק אותם מתוך הספרייה, עם קישור לעמוד ב-PDF.
- **שאילה:**

| מטרה | פקודה |
|---|---|
| רק שולחן הפיזיו | `python -m coachbot physio "אילו שרירים לחזק סביב ירך עם קרע בלברום?"` |
| שני המעגלים יחד | `python -m coachbot physio "..." --with-coaches` או `python -m coachbot cabinet "..." --table all` |
| חבר אחד | `python -m coachbot physio "..." --member meakins` |

- ברירת המחדל של `cabinet` נשארה קבינט המאמנים בלבד. שאלה על כאב או פציעה שם מציעה לשאול גם את שולחן הפיזיו.
- בממשק: לשונית "שולחן פיזיו", ובלשונית הקבינט בורר "מעגל: מאמנים / שולחן פיזיו / שניהם יחד".
- **גבול:** זה תוכן חינוכי כללי שהם פרסמו לציבור, לא אבחון ולא תוכנית טיפול. כל תשובה של השולחן פותחת בהערה הזו.
- **אינסטגרם ופייסבוק** לא נאספו אוטומטית (דורשים התחברות). מה שנחסם רשום בסעיף "מגבלות הפרופיל" של כל חבר וב-`data/physio/<id>/report.md` (מקומי).

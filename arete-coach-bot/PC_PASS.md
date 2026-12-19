# סבב מקורות מהמחשב (הוראות לדביר)

## שלב 1: לפתוח סשן במחשב
1. במחשב DESKTOP-3EOR29K פותחים את אפליקציית Claude, נכנסים ל-Claude Code ובוחרים את התיקייה
   `dvirbasson6-blip.github.io-claude-arete-coaching-bot-6srzbs`.
2. מדביקים לסשן את כל הטקסט שבתוך המסגרת למטה, כמו שהוא.
3. הסשן יבקש אישורים: להתקנות, ל-git ולגישה לאתרים. לאשר.
4. כשהוא מסיים, הוא מעלה את השינויים ל-GitHub. אז לכתוב בסשן בענן: "המחשב סיים". אמשוך את השינויים, אבדוק אותם ואדווח.

## שלב 2: הטקסט להדבקה

```
אתה עובד על הריפו הזה, בענף claude/arete-coaching-bot-6srzbs, בתיקייה arete-coach-bot.
המשימה: להעמיק את פרופילי המאמנים ממקורות חינמיים וציבוריים, שחסומים בענן אבל פתוחים מהמחשב הזה.

הכנה:
1. git fetch origin claude/arete-coaching-bot-6srzbs && git checkout claude/arete-coaching-bot-6srzbs && git pull
2. cd arete-coach-bot && python setup_local.py
   הסקריפט מתקין את התלויות ובודק גישה לתמלילי יוטיוב. אם הבדיקה נכשלת, תעצור ותדווח את השגיאה.
3. תקרא את README.md, את profiles/oreb.md (דוגמה למבנה) ואת config/coaches.json (ערוצים ושמות של כל מאמן).

סדר עדיפויות, מהחלש לחזק:
1. rambod (Hany Rambod): הפרופיל דל.
2. coan (Ed Coan): כמעט הכל ממקורות משניים.
3. efferding (Stan Efferding): כמעט הכל מראיון אחד.
4. oreb (Sebastian Oreb): הרבה ממקורות משניים.
5. helms, schoenfeld, nuckols.
6. tate: מאמרים מ-elitefts.
7. אם נשאר זמן: tuchscherer, cwsmith, daru, jamieson, aragon, aceto, sullivan, bryant.

מקורות מותרים: רק חינמיים וציבוריים.
- כתוביות של סרטוני יוטיוב בערוצים שב-coaches.json. עם yt-dlp, json3, בלי להוריד וידאו.
- מאמרים מלאים ב-t-nation.com (כולל archive.t-nation.com), elitefts.com, barbend.com, jtsstrength.com, strongerbyscience.com, 3dmusclejourney.com, 8weeksout.com, reactivetrainingsystems.com, mountaindogdiet.com.
- פודקאסטים: רק אם יש להם תמליל ציבורי.
- אסור: תוכן בתשלום, עקיפת paywall או התחברות, אינסטגרם, ושימוש ב-vidIQ או בכל שירות בתשלום.
- ביוטיוב: אם מקבלים חסימה או 429, לחכות ולנסות שוב במרווחים. לא לנסות לעקוף בדיקת בוט.

כללי כתיבה לפרופיל (profiles/<id>.md). חובה לשמור על אותו מבנה ואותם כללים:
- עברית, בגוף שלישי. לעולם לא בגוף ראשון בשם המאמן.
- כל נקודה מסתיימת ב-[מקור: URL]. ביוטיוב: URL&t=SECONDS של הרגע המדויק.
- נקודה שלא נלקחה מהמאמן עצמו מסומנת "(מקור משני)".
- יישום ל-MMA מסומן "(יישום של Claude, לא של <שם>)".
- לבדוק שהדובר בסרטון הוא באמת המאמן. בערוצי מותג, שהמאמן מופיע בכותרת או מדבר בקטע.
- לא להמציא מספרים, פרקים או עמודים.
- להוסיף נקודות חדשות ולתקן נקודות משניות כשנמצא להן מקור ראשוני. לא למחוק נקודות קיימות.
- תמלילים וטקסטים מלאים נשמרים רק ב-data/ (שלא עולה ל-git). הריפו ציבורי, אז לא לעשות commit לטקסט של ספרים, מאמרים או תמלילים. רק לסיכומים בפרופיל.

בדיקה ושמירה:
1. python -m coachbot cabinet-lint. צריך לצאת 0 עם בעיות.
2. python -m unittest discover -s tests. צריך לעבור.
3. commit לכל מאמן בנפרד, ואז git push origin claude/arete-coaching-bot-6srzbs.
   אם ה-push נדחה: git pull --no-rebase ואז push שוב. בלי force.
4. בסוף, דוח קצר בעברית, לכל מאמן: כמה נקודות נוספו, מאילו מקורות, ומה עדיין חסר או היה חסום.
```

## אם משהו נתקע
- **`python` לא מזוהה:** להתקין Python 3.10 ומעלה מ-python.org, ולסמן בהתקנה "Add to PATH".
- **יוטיוב נכשל בבדיקה:** לנסות שוב מאוחר יותר, או מרשת אחרת.

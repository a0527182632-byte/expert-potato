# SmartCart · מפת המאגר (SC-00, 11.12.2026)

מיפוי של הקוד בפועל. מקור לבחירת משימות ולבדיקות. לא נעשה שינוי בהתנהגות הקוד.

## חלקי המערכת
| חלק | איפה | מה עושה |
|---|---|---|
| אפליקציית הרשת | `site/index.html` (קובץ אחד, ~9 סקריפטים inline), `site/sw.js`, `site/manifest.webmanifest` | הרשימה, השוואה, קטלוג, ברקוד, כשרות, מצב עריכה, סנכרון Firebase. מתפרסם ל-GitHub Pages. |
| נתוני מחירים לאתר | `data/` (נוצר בפרסום, לא במאגר): `index.json`, `city-<n>.json` או תיקיות מפוצלות, `kashrut.json`, `branches/` | פורמט קובץ עיר מתועד בראש `server/smartcart_parser/webexport.py`. מחיר לפי ברקוד × רשת, מסניף אחד בעיר. |
| קבצים סטטיים | `site/branches.json`, `site/kosher-extra.json`, `site/firebase-config.json` (הגדרת לקוח ציבורית), `site/cat/*.jpg` | סניפים, רשימת כשרות נוספת, תמונות מחלקות. |
| מילוי עגלה | `site/cart.js` = `android/app/src/main/assets/cart.js` (זהים) + סימנייה מקודדת `RL_BM` בתוך index.html | מאמצים לרמי לוי, Self Point (מהדרין ועוד), חצי חינם, שופרסל/ויקטורי/יוחננוף/קרפור. עוצר לפני תשלום. |
| אנדרואיד | `android/` (WebView: `MainActivity.java`, `ShopActivity.java`) | בנייה ב-CI בלבד (`build-apk.yml`), חתימה מחוץ ל-GitHub. |
| שרת מחירים | `server/smartcart_parser/` (Python, ספרייה סטנדרטית), `server/run_daily.sh`, `server/kashrut_*.py` | מוריד קבצי שקיפות, SQLite, מייצא קבצי עיר. רץ בשרת Oracle מ-`main`. |
| מפת מערכת | `site/map/index.html` | מצב חי של כל החלקים, `status.json`. |
| GitHub Actions | `.github/workflows/` | `deploy` (Pages), `pull-prices` (cron, מושך מהשרת), `build-apk`, `status`, `server-probe`, `server-watch`. |
| עיצוב | `design/` (`STATE.md`, `DESIGN_SYSTEM.md`, `tools/`) | צילומים, נתוני דמו, smoke. |

## בדיקות קיימות (אומתו 11.12, כולן עוברות)
ההגדרה ב-`project-test-plan.json`, הרצה: `manager.py verify`.
1. תחביר Python בכל הקוד (`compileall`).
2. תחביר JS של `cart.js` (אתר ואנדרואיד).
3. בדיקות יחידה של ה-parser: `server/tests/test_parser.py` (16 בדיקות, הועתקו לכאן מתיקיית הפרויקט; קבצי דוגמה ב-`server/tests/fixtures`).
4. מנוע מחיר הסל: `tests/web/basket.test.js` (13 תרחישים, קורא את הפונקציות מתוך site/index.html).
5. smoke באתר עם נתוני דמו, טלפון ומחשב: `design/tools/run_smoke.sh` (20 בדיקות; צריך node + playwright).

## פערים
- ב-CI רצות ל-PR רק הבדיקות המהירות (`.github/workflows/tests.yml`); smoke רץ מקומית.
- בניית APK לא אפשרית בסביבה הזו (אין Android SDK); רק ב-GitHub Actions.
- אין בדיקות לכשרות "לא ידוע" ולמתאמי עגלה.
- תמונות מוצרים / OpenFoodFacts / pricez חסומים ברשת של סביבת הבדיקה (לא תקלה באפליקציה).

## לא לגעת בלי אישור
מפתח חתימה (`keystore/` בתיקיית הפרויקט, לא במאגר), כללי Firestore, פרסום נתונים ל-Pages, `server/oci_create.sh`, מיזוג ל-main.

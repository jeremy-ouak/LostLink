[![Board Status](https://dev.azure.com/jouaknin/b9d0577d-9019-435a-b2df-77c42f37cf28/3427ec50-d5ff-4683-9da2-6426baa565e7/_apis/work/boardbadge/29e27737-1c72-4a2e-b1a4-68778fb20678)](https://dev.azure.com/jouaknin/b9d0577d-9019-435a-b2df-77c42f37cf28/_boards/board/t/3427ec50-d5ff-4683-9da2-6426baa565e7/Microsoft.RequirementCategory)
# LostLink

<div dir="rtl">

מערכת לאיתור חפצים שאבדו ולהחזרתם לבעליהם. לאחר הרשמה או כניסה לחשבון, אפשר לבחור **איבדתי חפץ** או **מצאתי חפץ**, לבחור קטגוריה ולמלא טופס דיווח. הדיווח נשמר בחשבון המחובר ונוצרת בקשת התאמה במצב המתנה. מסך `/demo` הוא להדגמה בלבד ואינו שולח דיווחים.

## איך המערכת פועלת

בפתיחת המסך, ממשק React שולח שתי בקשות קריאה. Vite מעביר אותן לשירות הפנימי `backend` בפורט 8000. שרת FastAPI קורא את הנתונים מ־Supabase ומחזיר אותם לממשק. שני השירותים פועלים ב־Docker Compose ומסד הנתונים משותף לצוות בענן.

| מידע שמופיע במסך | בקשת API | טבלה ב־Supabase |
| --- | --- | --- |
| סוגי הדיווח והנחיות לבחירה | `GET /api/report-types` | `public.report_types` |
| קטגוריות החפצים | `GET /api/categories` | `public.item_categories` |
| יצירת דיווח (טקסט ותמונה אופציונלית) | `POST /api/reports` | `public.reports`, `public.match_requests` |
| קריאת דיווח אישי | `GET /api/reports/{report_id}` | דיווחי בעל החשבון בלבד |
| השלמת סימני זיהוי למציאה | `POST /api/reports/{report_id}/clues` | `lostlink_private.report_evidence` |
| תקצירי מציאות שאושרו לדיווח אובדן | `GET /api/reports/{loss_id}/found-summaries` | סוג הדיווח וקוד הקטגוריה בלבד |

## הכנה ראשונית

נדרשים Git, תוכנת Docker Desktop פועלת עם Docker Compose, חיבור לאינטרנט וגישה לפרויקט Supabase המשותף. Docker מתקין את תלויות Python ו־Node.js בתוך הקונטיינרים.

### 1. הורדת הקוד

אם כבר יש עותק מקומי, פתחו את תיקיית הפרויקט ב־VS Code ודלגו לסעיף הבא. להורדת עותק חדש, הריצו ב־PowerShell את הפקודות הבאות.

</div>

```powershell
git clone https://github.com/jeremy-ouak/LostLink.git
Set-Location LostLink
```

<div dir="rtl">

ודאו שהענף הנוכחי כולל את `backend`, את `frontend` ואת `docker-compose.yml`. לבדיקת הגרסה המשותפת יש לעבוד על אותו מזהה גרסה ב־`main` בכל הצוות.

### 2. הגדרת החיבור ל־Supabase

הריצו את כל הפקודות משורש המאגר, בתיקייה שבה נמצא `docker-compose.yml`. הפקודה הבאה יוצרת קובץ הגדרות מקומי רק אם הוא עדיין חסר.

</div>

```powershell
if (-not (Test-Path -LiteralPath ".env")) {
    Copy-Item -LiteralPath ".env.example" -Destination ".env"
}
```

<div dir="rtl">

פתחו את `.env` בעורך ומלאו את שני הערכים של הפרויקט המשותף.

| משתנה | ערך נדרש |
| --- | --- |
| `SUPABASE_URL` | כתובת הפרויקט ב־Supabase, ללא הנתיב `/rest/v1` |
| `SUPABASE_PUBLISHABLE_KEY` | מפתח הפרסום של הפרויקט, המתחיל ב־`sb_publishable_` |

הקובץ `.env` נשאר במחשב המקומי. הקובץ `.env.example` במאגר מכיל ערכי דוגמה בלבד. אין להכניס מפתחות לקוד הממשק.

טבלאות הקטגוריות וסוגי הדיווח קיימות בפרויקט המשותף. תכונות הדיווח דורשות גם את המיגרציות `001_reports.sql`, `002_private_images.sql`, `003_report_details.sql` ו־`004_found_summaries.sql`. המיגרציה האחרונה מאפשרת צפייה בתקצירים רק לאחר מתן הרשאה מפורשת לזוג דיווחים. אין להריץ אותן עצמאית על מסד הנתונים המשותף: יש לתאם עם הצוות, לבדוק תחילה את מצב הסכימה ולוודא איזו גרסה כבר הותקנה. הוראות הבדיקה וההתקנה נמצאות ב־[docs/e1/README.md](docs/e1/README.md) וב־[docs/reports/VERIFICATIONS.md](docs/reports/VERIFICATIONS.md). אין להריץ את קובצי הבדיקות שבתיקיית `database/tests` על מסד הנתונים המשותף.

## הפעלת המערכת

</div>

```powershell
docker compose config --services
docker compose up -d --build
docker compose ps
```

<div dir="rtl">

ודאו שהשירותים `backend` ו־`frontend` פועלים. לאחר שהשרת במצב `healthy` והממשק סיים לעלות, פתחו את [מסך הפתיחה](http://localhost:5173). אפשר לעיין גם ב[תיעוד FastAPI](http://localhost:8000/docs).

כדי לראות את יומן ההפעלה בזמן אמת, אפשר להפעיל את המערכת באמצעות `docker compose up --build` ולהריץ את הבדיקות בחלון PowerShell נוסף.

## בדיקות

### בדיקת החיבור מקצה לקצה

כשהמערכת פועלת, הריצו מתוך שורש המאגר את הבדיקה הבאה. היא שולחת את שתי בקשות הקריאה דרך Vite ו־FastAPI ובודקת שהתקבלו הקודים הצפויים ותוויות בעברית.

</div>

```powershell
docker compose exec -T frontend node smoke.mjs
```

<div dir="rtl">

הפלט הצפוי עם נתוני ההדגמה הנוכחיים הוא שלוש קטגוריות ושני סוגי דיווח.

</div>

```text
OK /api/categories 3
OK /api/report-types 2
```

<div dir="rtl">

### בדיקות יחידה

</div>

```powershell
docker compose exec -T frontend npm test
```

<div dir="rtl">

הבדיקות מכסות את טעינת הקטגוריות וסוגי הדיווח, הרשמה, כניסה, יציאה, אימות חיבור, שמירת דיווחים, העלאת תמונות והשלמת סימנים חסויים. הן משתמשות בנתוני בדיקה מקומיים ואינן יוצרות דיווחים במסד הנתונים המשותף.

### בדיקה ידנית בדפדפן

1. פתחו את [מסך ההדגמה](http://localhost:5173/demo). ודאו שהקטגוריות מוצגות ושהבחירה בהן חסומה עד לבחירת סוג דיווח.
2. בחרו **איבדתי חפץ** ואז **מפתחות**. ודאו ששתי הבחירות מופיעות בסיכום.
3. עברו ל־**מצאתי חפץ**. ודאו שטקסט ההנחיה השתנה והקטגוריה הקודמת התאפסה.
4. בחרו **תיקים** ולחצו על **התחלה מחדש**. ודאו ששתי הבחירות התאפסו.
5. במסך האישי, לאחר כניסה לחשבון, בחרו סוג וקטגוריה. ודאו שטופס מתאים נפתח וכולל תיאור, מועד, מקום ותמונה אופציונלית.
6. נסו לשלוח טופס ללא תיאור וללא תמונה. ודאו שמוצגת הודעת שגיאה ולא מתקבל אישור שמירה.
7. בסביבת בדיקה בלבד, שלחו דיווח עם נתונים פיקטיביים. ודאו שהאישור מוצג רק לאחר תשובת הצלחה מהשרת, ושפרטי הדיווח ניתנים לקריאה רק בחשבון היוצר.
8. בדיווח מציאה ללא סימנים, ודאו שמופיעה בקשה להשלמת סימני זיהוי. בדקו שהסימנים אינם מופיעים בתקציר או בפרטי הדיווח המוצגים.

9. שמרו את מספר הדיווח לצורך הבדיקה בלבד. לאחר רענון הדף, פתחו את הדיווח לפי מספרו. ודאו שהפרטים מוצגים רק בחשבון שיצר את הדיווח ושהם נעלמים כשעוברים למספר שאינו נגיש.
10. בעמוד אובדן לחצו על הצגת תקצירי מציאות. בלי אישור אין תקצירים. בסביבת בדיקה מבודדת, לאחר מתן אישור לזוג מסוים, ודאו שמוצגים רק סוג וקטגוריה. לאחר ביטול האישור ובקשה חוזרת, התקציר נעלם. אין לשנות הרשאות בבסיס המשותף לצורך ההדגמה.

## פתרון תקלות ועצירה

אם המסך לא נטען, בדקו את מצב השירותים ואת יומני ההפעלה.

</div>

```powershell
docker compose ps
docker compose logs --tail 50 frontend backend
```

<div dir="rtl">

- אם הממשק עולה אך הנתונים חסרים, בדקו ישירות את [הקטגוריות](http://localhost:8000/api/categories) ואת [סוגי הדיווח](http://localhost:8000/api/report-types). אם התקבלה רשימה ריקה, בדקו את הנתונים ואת הרשאות הקריאה בטבלה המתאימה.
- אם שתי הבקשות מצליחות בפורט 8000 אך נכשלות בממשק, בדקו את הגדרת העברת הבקשות בקובץ [vite.config.js](frontend/vite.config.js).
- לאחר שינוי בקוד או בהגדרות הריצו שוב `docker compose up -d --build`.

בסיום העבודה, עצרו את השירותים המקומיים.

</div>

```powershell
docker compose down
```

## Sprint 2 • Mes annonces et traitement serveur

[Tester ensemble le moteur de Jérémie et le worker de Daniel](docs/sprint2/integration.md).
Le premier contrôle fonctionne sans clé. Le test avec Gemini se lance séparément, uniquement sur le serveur de test.
Le [guide de la démo bilingue](docs/sprint2/README.md) décrit le mode hors ligne, les autorisations et le suivi des demandes.
Le site du labo est accessible sur http://127.0.0.1:5180/sprint2/ lorsque le service demo est actif.

[![Board Status](https://dev.azure.com/jouaknin/b9d0577d-9019-435a-b2df-77c42f37cf28/3427ec50-d5ff-4683-9da2-6426baa565e7/_apis/work/boardbadge/29e27737-1c72-4a2e-b1a4-68778fb20678)](https://dev.azure.com/jouaknin/b9d0577d-9019-435a-b2df-77c42f37cf28/_boards/board/t/3427ec50-d5ff-4683-9da2-6426baa565e7/Microsoft.RequirementCategory)
# LostLink
# LostLink

<div dir="rtl">

מערכת לאיתור חפצים שאבדו ולהחזרתם לבעליהם. בגרסת שלב ג׳ אפשר לבחור **איבדתי חפץ** או **מצאתי חפץ**, לבחור קטגוריה ולראות סיכום של הבחירה. הבחירה נשמרת בזיכרון הדפדפן עד לאיפוס או לרענון הדף. בשלב זה אין שליחה או שמירה של דיווח.

## איך המערכת פועלת

בפתיחת המסך, ממשק React שולח שתי בקשות קריאה. Vite מעביר אותן לשירות הפנימי `backend` בפורט 8000. שרת FastAPI קורא את הנתונים מ־Supabase ומחזיר אותם לממשק. שני השירותים פועלים ב־Docker Compose ומסד הנתונים משותף לצוות בענן.

| מידע שמופיע במסך | בקשת API | טבלה ב־Supabase |
| --- | --- | --- |
| סוגי הדיווח והנחיות לבחירה | `GET /api/report-types` | `public.report_types` |
| קטגוריות החפצים | `GET /api/categories` | `public.item_categories` |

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

ודאו שהענף הנוכחי כולל את `backend`, את `frontend` ואת `docker-compose.yml`. לפני המיזוג ל־`main`, אם ענף מסך הפתיחה כבר זמין ב־GitHub, אפשר לעבור אליו באמצעות `git switch feature/accueil-jeremy`.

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

**מסד הנתונים המשותף כבר מוכן.** אין צורך ליצור טבלאות מחדש בכל מחשב. טבלת הקטגוריות מכילה את העמודות `code` ו־`label_he`. טבלת סוגי הדיווח כוללת גם את `description_he`. הסקריפט [report_types.sql](database/report_types.sql) מיועד להקמה ראשונית בלבד. כדי שהממשק יוכל לקרוא את התוויות, נדרשות הרשאת קריאה ומדיניות RLS מתאימה לתפקיד `anon` בשתי הטבלאות.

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

בתצורה הנוכחית צפויות שמונה בדיקות שעוברות ואפס כישלונות. הבדיקות מכסות את עיבוד תשובות ה־API, לרבות רשימה ריקה, קודים כפולים, תוויות חסרות, שגיאות HTTP ותשובה בפורמט שגוי. הן משתמשות בנתוני בדיקה מקומיים.

### בדיקה ידנית בדפדפן

1. פתחו את [מסך הפתיחה](http://localhost:5173). ודאו שהקטגוריות מוצגות ושהבחירה בהן חסומה עד לבחירת סוג דיווח.
2. בחרו **איבדתי חפץ** ואז **מפתחות**. ודאו ששתי הבחירות מופיעות בסיכום.
3. עברו ל־**מצאתי חפץ**. ודאו שטקסט ההנחיה השתנה והקטגוריה הקודמת התאפסה.
4. בחרו **תיקים** ולחצו על **התחלה מחדש**. ודאו ששתי הבחירות התאפסו.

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

[Guide de la branche de Daniel, essais locaux et contrat proposé](docs/sprint2/README.md).
Dans un labo initialisé avec les migrations 005 et 006, lancer le traitement simulé avec
`docker compose -p lostlink-daniel -f .\lab\compose.yml exec -d demo python -B report_jobs.py --lab`.
Le site bilingue du labo est accessible sur http://127.0.0.1:5180/sprint2/ lorsque le service demo est actif.

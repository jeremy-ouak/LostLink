# LostLink · E1 · דיווחי אובדן ומציאה

<div dir="rtl">

המשימה שייכת ל־US04 וקשורה ל־US05. הקבצים מתארים את בסיס הנתונים ואת מבנה המידע המשותף. דוגמאות ה־JSON מיועדות לעבודה של דוד על הטפסים לפני החיבור לשרת. כל הנתונים בדוגמאות בדויים.

</div>

## דוגמאות לדוד

| מסלול | נתוני הטופס | אישור שמירה לדוגמה |
| --- | --- | --- |
| אובדן, תיק כחול ומיקום לא ידוע | [lost.request.json](lost.request.json) | [lost.response.json](lost.response.json) |
| מציאה, מיקום משוער וסימן חסוי | [found.request.json](found.request.json) | [found.response.json](found.response.json) |

<div dir="rtl">

המערכת מגדירה את הבעלים לפי החיבור המאומת בשרת. אין לשלוח מהטופס מזהה משתמש, תפקיד, סטטוס או נתיב אחסון. אלה דוגמאות לשדות של פעולת השמירה העתידית. בקשת HTTP ל־FastAPI תוגדר עם דניאל ב־F3. אין להציג הצלחה אמיתית על בסיס הדוגמאות.

</div>

| שדה | משמעות וכללים |
| --- | --- |
| `report_type` | `lost` או `found`, מתוך `report_types.code` |
| `category_code` | קוד מהטבלה `item_categories`, למשל `bags`, `electronics`, `keys` |
| `description` | טקסט, תמונה או שניהם. רווחים בלבד אינם תוכן |
| `event_start` | תחילת חלון הזמן או זמן האירוע, עם אזור זמן |
| `event_end` | סיום החלון. כשאין ערך, הסיום שווה להתחלה. הסיום אינו קודם להתחלה |
| `location_kind` | מקום ידוע `known`, משוער `approximate`, או לא ידוע `unknown` באובדן בלבד |
| `location_label` | נדרש במקום ידוע או משוער. במקרה של מקום לא ידוע יש לאפס לערך ריק |
| `private_clues` | סימנים חסויים של המוצא בלבד. אינם חלק מהתקציר |
| קובץ | הקובץ נשלח בנפרד עם הטופס ב־F3. שרת E3 יספק הפניה פנימית לאחר העלאה מוצלחת |

<div dir="rtl">

במציאה ללא סימן אפשר להשמיט את `private_clues`. במקרה כזה מחזירים `needs_more_clues=true` ומבקשים השלמה לפני אימות בעלות. ערך שלילי אינו מוכיח בעלות. בדיקת איכות הסימנים תיעשה בשלב המתאים. אין להציג את התמונה המקורית או את הסימנים למאבד. אישור השמירה מציין שהבקשה להתאמה ממתינה לטיפול.

</div>

## Intégration pour Daniel et Jeremy

| Objet | Règle |
| --- | --- |
| `public.reports` | Auteur lié à `auth.users.id`, type et catégorie existants, contenu, période, lieu, statut. Lecture limitée au propriétaire par RLS. |
| `public.match_requests` | La clé `report_id` garantit une seule demande par annonce. État initial `pending`. Le propriétaire peut lire son état. |
| `lostlink_private.report_evidence` | Zéro ou une note par trouvaille. Une clé étrangère composée interdit de l’attacher à une perte. |
| `lostlink_private.report_photos` | Registre des fichiers privés prêts. La référence interne et le propriétaire doivent correspondre. La table ne contient pas les images. |
| `public.ll_create_report` | Opération SQL appelée sous l’identité Supabase authentifiée. Délègue l’écriture à une fonction privée à chemin de recherche fixe. Échec d’une étape = annulation de toute la sauvegarde. |

La base ne donne à `anon` aucun accès aux nouvelles tables. Le rôle `authenticated` peut lire ses propres annonces et demandes, et exécuter l’opération de création. Il ne peut pas modifier les tables directement, lire les indices ou consulter les chemins de stockage. Garder `lostlink_private` hors des schémas exposés de la Data API. Les futures opérations de gestion doivent faire l’objet de droits explicites.

### Limites et passage au backend

1. Le navigateur parle à FastAPI. Pour E4 et F4, le serveur devra valider la session B2 puis appeler la RPC avec le jeton d’accès **de cet utilisateur** gardé côté serveur. Le cookie local `ll_session` et la seule clé publiable ne fournissent pas une identité à `auth.uid()`. Une requête anonyme doit échouer. Ne pas communiquer le jeton au navigateur, au dépôt ou aux journaux.
2. Avec la Data API, la route SQL est `POST /rest/v1/rpc/ll_create_report`. Mapper les champs du formulaire aux paramètres préfixés par `p_`, par exemple `report_type` devient `p_report_type`. Le propriétaire est calculé en base. Le chemin HTTP de l’application reste à intégrer. Les exemples de réponse omettent volontairement les indices, l’auteur et l’original.
3. La RPC est exécutable sous un vrai jeton Supabase authentifié, y compris directement via la Data API. Ne faire reposer aucune contrainte de propriété sur le seul formulaire. Les vérifications de déconnexion locale et de révocation des sessions réelles relèvent de B2, B4 et B5.
4. E3 mettra en place le stockage privé et l’enregistrement par un mécanisme serveur de confiance. Une fois le transfert vérifié, le backend pourra passer `p_photo_id`. En cas d’échec, refuser la publication et traiter l’éventuel fichier temporaire. Les photos et la vérification des indices ne sont pas opérationnelles dans E1 seule.
5. L’accusé de réception décrit une demande en attente. Aucun moteur de rapprochement ne tourne ici. Une nouvelle soumission crée une nouvelle annonce. La clé unique de la demande protège une même annonce, sans dédupliquer deux soumissions du formulaire. Les statuts d’annonce proposés correspondent à attente, recherche, attente de retour, annulation et restitution.
6. Supprimer un compte Supabase supprime ses lignes d’annonce, de demande, de preuve et de métadonnées par cascade. Aucun fichier Storage n’est supprimé par cette migration. Définir son cycle de vie lors de E3.

## Validation et mise en place

Depuis la racine du dépôt, le test isolé ne nécessite ni fichier `.env` ni accès à Supabase.

```sh
docker compose -p lostlink-e1 -f database/tests/compose.e1.yml run --rm check
```

Le résultat final attendu du test est `E1_LOCAL_OK`. Il simule les identités dans un PostgreSQL temporaire. Aucun script situé dans `database/tests` ne doit être exécuté sur la base partagée. Voir [le relevé local](validation.md).

Après revue de la migration et coordination dans le groupe, sur le projet de développement choisi, ouvrir Supabase SQL Editor.

1. Exécuter [le contrôle préalable](../../database/checks/e1_before.sql). Il faut 10 lignes OK. En cas de STOP ou d’erreur, vérifier le schéma réel et les éventuels objets existants avant toute modification.
2. Une seule personne exécute [la migration 001](../../database/001_reports.sql) une fois. Elle ne remplace aucun objet et ne recrée aucune catégorie. Le nom `lostlink_private` doit être libre. Les deux colonnes `code` doivent être textuelles et uniques.
3. Exécuter [le contrôle après installation](../../database/checks/e1_after.sql). Attendre 9 lignes OK. Rejouer le test d’accueil `docker compose exec -T frontend node smoke.mjs` avec le projet démarré. Conserver les preuves réelles dans E1.
4. Si la migration est déjà installée, utiliser le contrôle après installation. Pour changer une migration partagée, créer une nouvelle migration revue par l’équipe. Ne pas supprimer les objets existants pour contourner un conflit.

### Références techniques

[Supabase Auth et les clés étrangères](https://supabase.com/docs/guides/auth/managing-user-data) · [RLS](https://supabase.com/docs/guides/database/postgres/row-level-security) · [Data API](https://supabase.com/docs/guides/api/securing-your-api) · [Fonctions PostgreSQL](https://www.postgresql.org/docs/current/sql-createfunction.html)

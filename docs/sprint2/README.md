# LostLink • Sprint 2 • DN01 à DN12

**28 décembre 2026** · [Tester le moteur de Jérémie avec le worker de Daniel](integration.md). Les résultats du 26 décembre ci-dessous restent ceux de la version initiale. [Diagramme du traitement](workflow.puml).

## Rejouer la démo locale sans appel externe

Dans PowerShell, depuis le dépôt. Le labo utilise les deux conteneurs existants du projet `lostlink-daniel` et des comptes fictifs. La base vit en mémoire. **La recréer efface les exemples du labo.** Conserver d'abord les exemples utiles. Ne jamais lancer les contrôles sur Supabase. Les commandes ci-dessous sont destinées à un labo vide. Si le labo du Sprint 1 est déjà lancé avec les anciennes migrations, sauvegarder les exemples avant de relancer la base avec `docker compose -p lostlink-daniel -f .\lab\compose.yml up -d --build --force-recreate --wait` à la place de la première commande.

```powershell
docker compose -p lostlink-daniel -f .\lab\compose.yml up -d --build --wait
docker compose -p lostlink-daniel -f .\lab\compose.yml exec -T demo python -B check_jobs.py
docker compose -p lostlink-daniel -f .\lab\compose.yml exec -d demo python -B report_jobs.py --lab --simulate
Start-Process "http://127.0.0.1:5180/sprint2/"
```

Attendre `US06_US10_LAB_OK` avant de lancer le processus permanent. En cas de base non vide, ignorer le test et utiliser le labo existant seulement si la migration est à jour. Lancer le worker une seule fois. Il s'arrête avec le conteneur demo. Pour contrôler une seule demande, utiliser `exec -T demo python -B report_jobs.py --lab --simulate --once`. Pour les tests de régression du Sprint 1, utiliser un labo frais, sans worker actif.

- La racine `/` garde le testeur d’origine. `/sprint2/` utilise les routes FastAPI, les sessions fictives et PostgreSQL. Créer une perte avec A, puis une trouvaille avec B sur le même navigateur. Les exemples du labo sont en hébreu pour les deux langues de l’interface. Ce mode de démonstration par mot commun reste réservé aux régressions. Fermer ce worker avant le test intégré. Ouvrir le menu de compte pour se déconnecter. Attendre le traitement, se reconnecter avec A et cliquer sur Actualiser.
- Avec exactement une perte de A et une trouvaille de B, accorder une permission de test avec `docker compose -p lostlink-daniel -f .\lab\compose.yml exec -T demo python -B check_summaries.py pair`. Revenir à la liste, rouvrir la fiche. Remplacer `pair` par `unpair` et rouvrir pour vérifier le retrait. Le contrôle est réservé à l’opérateur du labo.
- La démonstration statique hébergée hors du labo utilise une simulation dans le navigateur. Son historique est fictif. Le traitement effectif après déconnexion est testé séparément par `check_jobs.py`.
- Une erreur 401 demande une reconnexion. Une 404 protège aussi les annonces des autres comptes. Une 502 impose de relire avant de réessayer un envoi. Un échec de `JOB_UPGRADE_OK` impose de vérifier les journaux du service database. Ne pas recopier les marqueurs `_OK` dans PowerShell.

## Contrat proposé pour David • US06 #9

Le cookie de session détermine le compte. Aucun identifiant de propriétaire n’est fourni par le client. Les lectures ont `Cache-Control: no-store`. Après déconnexion, effacer la vue et annuler les lectures en cours via AbortController.

- `loadMyReports(signal)` appelle `GET /api/reports`. Une liste vide donne HTTP 200 et `{"reports":[]}`. Les six champs de la carte sont ceux de l’exemple. Les données viennent de Supabase avec le jeton de l’utilisateur et des règles RLS.
- `loadReport(id, signal)` appelle `GET /api/reports/{id}`. Les actions autorisées sont `complete_clues` pour une trouvaille active sans indice et `read_summaries` pour une perte active. Une permission de lecture n’assure aucune suggestion. Les fonctions renvoient `{ok:true,data}` ou `{ok:false,code}`.
- `loadFoundSummaries(id,signal)` conserve le contrat 004. Seuls le type et la catégorie traversent la frontière entre les comptes. Aucune indication privée, explication libre, identité, position ou photo. Aucun accès de contact. Une autorisation explicite est nécessaire et disparaît si une version change. Le motif J08 est lu séparément via `loadMatchReasons`, sous contrôle de la migration 007.

Exemple fictif de liste

```json
{"reports":[{"report_id":"88888888-8888-4888-8888-888888888888","report_type":"found","category_code":"bags","event_start":"2026-12-15T07:00:00Z","status":"searching","match_status":"completed"}]}
```

Fiche correspondante

```json
{"report_id":"88888888-8888-4888-8888-888888888888","report_type":"found","category_code":"bags","event_start":"2026-12-15T07:00:00Z","event_end":"2026-12-15T07:00:00Z","description":"Sac orange","location_kind":"known","location_label":"Bibliothèque","status":"searching","match_status":"completed","has_photo":false,"needs_more_clues":true,"allowed_actions":["complete_clues"],"summary":{"report_type":"found","category_code":"bags"}}
```

## Contrat du worker avec le moteur de Jérémie • US10 #15

Les migrations 005 et 006 installent la liste et la file après les migrations 001 à 004. La migration 007 ajoute les motifs autorisés. Le rôle `lostlink_worker` nécessite un compte de connexion dédié. Seules ses deux fonctions privées sont nécessaires au traitement. En dehors du labo, installer `worker/requirements.txt` et fournir `LL_WORKER_DSN` et `GEMINI_API_KEY` au processus serveur. La commande `python -B worker/report_jobs.py` charge directement le module du dossier `backend`. Seule la valeur `matching_engine` est acceptée si `LL_MATCH_MODULE` est définie. Dans le labo, les modes sont explicites. Voir le [guide de test commun](integration.md).

| Fonction du moteur | Contrat testé hors ligne |
|---|---|
| `pair_key(loss_id, lv, found_id, fv)` | Tuple canonique dans cet ordre, utilisé uniquement sur le serveur. Les identifiants restent en interne. |
| `compare_text(text, choices)` | Texte source et dictionnaire de textes sous références éphémères `c0`, `c1`… Retourner une liste de références distinctes du lot. `[]` indique un calcul négatif valide. Le moteur de Jérémie filtre les mots hébreux avant envoi. La limite réseau est de 45 s pour une réservation de 90 s. Un lot entièrement illisible échoue. Dans un lot mixte, les textes inutilisables sont écartés sans être enregistrés comme des résultats négatifs. |
| Panne | `TimeoutError` ou `ConnectionError` pour la reprise. Réponse inconnue, illisible, doublon, référence inventée ou refus définitif donnent `failed`. Les réponses d’erreur et les textes ne sont pas journalisés. |

Les deux ordres de création sont pris en charge. Seuls deux comptes distincts, de types opposés, actifs, avec texte, sont comparés. Une photo seule reste recevable. Une modification de la description, du lieu, des dates, de la catégorie, de la photo, du type, du propriétaire ou de l’activité incrémente la version et remet la demande en attente. Un indice privé ne participe jamais au calcul.

Le serveur réserve une demande via `FOR UPDATE SKIP LOCKED` puis libère la transaction avant la comparaison. Le bail de 90 secondes protège la reprise. La date du prochain essai suit 5, 10, 20, 40, 80, 160 puis 300 secondes au maximum. Les résultats périmés sont ignorés. Un changement programme une nouvelle demande pour le côté modifié. La clé composite des deux versions empêche un second événement. La table des événements reste interne. Le besoin d’une notification réelle est hors périmètre.

## Résultats locaux du 26 décembre 2026

Environnement de test natif, FastAPI, PostgreSQL 16, deux comptes de laboratoire et un comparateur local par mot commun. Les données de test sont retirées à la fin. Les tests du Sprint 1 ont également été rejoués après un redémarrage du serveur. Docker Desktop, Supabase partagé, l'IA de Jérémie et la vue React de David restent à valider sur la version commune.

| État demandé | Liste et fiche propres A et B | Fiche croisée | Sans session |
|---|---|---|---|
| pending_match | 200, état conforme | 404 | 401 |
| searching | 200, état conforme | 404 | 401 |
| awaiting_return | 200, état conforme | 404 | 401 |
| cancelled | 200, état conforme | 404 | 401 |
| returned | 200, état conforme | 404 | 401 |

| Parcours, rejoué dans les deux ordres | Résultats et événements cumulés par scénario |
|---|---|
| Migration d’une demande existante | 1 demande identique conservée |
| Deux processus, une demande | 1 réservation, 1 processus inactif |
| Déconnexion, panne simulée, délai 5 s | 0 / 0, même demande en pending |
| Reprise puis nouvel essai après enregistrement | 1 / 1, aucun doublon |
| Bail expiré, ancien processus en retard | 1 / 1, ancien résultat refusé |
| Changement de la perte puis de la trouvaille | 2 / 2 puis 3 / 3 |
| Changement pendant le calcul | 3 / 3, résultats périmés rejetés |
| Deux validations concurrentes | 4 / 4, un seul ajout |
| Référence inventée, puis réponse vide valide | 4 / 4 et failed, puis 5 / 4 et completed |
| Objet annulé ou rendu | 5 / 4, aucun ajout |
| Même propriétaire | 0 / 0 dans un essai distinct |

[Capture avec autorisation](demo-approved.jpg) et [capture après retrait](demo-revoked.jpg) issues du site de simulation, en hébreu. Le contrôle API utilise une permission explicite puis sa révocation dans la base isolée. Les résultats de la branche temporaire sont dans le [compte rendu du 28 décembre](integration.md).

## Suivi Azure

| Tâche | Preuve ou dépendance |
|---|---|
| [DN01 #92](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/92) | [Activité du traitement](workflow.puml), accord collectif attendu |
| [DN02 #88](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/88) | [Routes privées](../../backend/reports.py), [RLS et liste](../../database/005_my_reports.sql) |
| [DN03 #89](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/89) | [Client de lecture](../../frontend/src/reportsApi.js), [contrôle des champs](../../backend/report_gateway.py) |
| [DN04 #90](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/90) | [Cinq états et deux comptes](../../lab/check_jobs.py) |
| [DN05 #93](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/93) | [Réservation](../../database/006_report_jobs.sql), [mise à niveau](../../database/tests/job_upgrade.sql) |
| [DN06 #94](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/94) | [Processus serveur](../../worker/report_jobs.py) et résultats ci-dessus |
| [DN07 #95](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/95) | [Moteur intégré et tests de version](../../lab/check_integration.py), appel réel à confirmer |
| [DN08 #96](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/96) | [Clé J04](../../backend/matching_key.py) et [unicité en base](../../database/006_report_jobs.sql) |
| [DN09 #97](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/97) | [503 et reprise hors ligne](integration-offline.txt), essai réel avec Jérémie à faire |
| [DN10 #98](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/98) | Changements de version et essais concurrents, [PR #8 ouverte](https://github.com/jeremy-ouak/LostLink/pull/8) |
| [DN11 #99](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/99) | Retours de revue et nouvel essai sur la version commune à venir |
| [DN12 #91](https://dev.azure.com/jouaknin/LostLink/_workitems/edit/91) | [Écran de test](../../lab/sprint2/), validation en attente de David et de Jérémie |

Contrôles additionnels depuis la racine, après installation des dépendances Python et Node du projet et de `worker/requirements.txt`.

```powershell
python -B -m unittest discover -s worker
Set-Location backend
python -B -m unittest discover -s tests
Set-Location ..\frontend
npm test
npm run build
Set-Location ..
```

# Vérifier la version de travail

Base de travail GitHub de la PR 5, commit 82cad69aed025e462b7007419cbee52a204a4a54. Le code des annonces utilise la session US02. Une copie de main qui ne contient pas cette session ne suffit pas. Après une fusion, contrôler les différences et retester.

## Test A · Sans compte et sans fichier .env

Depuis la racine du dépôt, avec Docker Desktop démarré en mode conteneurs Linux, lancer chaque ligne séparément. La première construction télécharge les images et les dépendances. Les deux premières commandes exécutent les tests du code puis le laboratoire lance une base vide. Aucune modification de la base commune.

```powershell
docker compose -p ll-tests -f lab/checks.yml run --rm --build -T backend
docker compose -p ll-tests -f lab/checks.yml run --rm --build -T frontend
docker compose -p lostlink-daniel -f lab/compose.yml up -d --build
docker compose -p lostlink-daniel -f lab/compose.yml ps
docker compose -p lostlink-daniel -f lab/compose.yml logs database
```

Repérer E1_LOCAL_OK, REPORTS_SQL_OK puis SUMMARY_SQL_OK dans les journaux d’initialisation. Ouvrir http://127.0.0.1:5180 exactement. Le laboratoire est indépendant des formulaires React de David. Les routes FastAPI, le contrôle de session, le module saveReport et les fonctions SQL sont exécutés. Le fournisseur d’identité et le transport vers Supabase sont simulés dans ce seul processus. Le serveur de production n’importe aucun module du laboratoire.

1. Compte A, perte, lieu inconnu et texte de test. Enregistrer, puis Relire. Résultats attendus 201 et 200. Conserver localement le numéro de test.
2. Compte B, même numéro, Relire. Attendre 404. Déconnexion puis Relire. Attendre 401. Le test automatisé B5 vérifie aussi la réutilisation de l’ancienne session.
3. Compte B, objet trouvé, lieu approximatif et photo PNG fictive. Effacer la description et laisser l’indice vide. Enregistrer. Vérifier le rappel. Compléter avec un indice fictif et relire. La réponse porte needs_more_clues=false et has_photo=true. Aucune photo et aucun indice ne doivent être renvoyés. Vérifier 404 avec A.
4. Après ces deux créations, la commande de comptage ci-dessous doit donner deux annonces et deux demandes. Redémarrer seulement demo, attendre le démarrage puis se reconnecter et relire les deux fiches depuis chaque compte. Refaire le comptage.

```powershell
docker compose -p lostlink-daniel -f lab/compose.yml exec -T database psql -U postgres -d lostlink_e1_sandbox -c "select (select count(*) from public.reports) as annonces, (select count(*) from public.match_requests) as demandes"
docker compose -p lostlink-daniel -f lab/compose.yml restart demo
```

### Contrôler le résumé de F4

Dans un laboratoire neuf, faire une seule fois les 12 étapes guidées à l’adresse indiquée plus haut. À la dernière étape, A relit sa propre perte. Aucune trouvaille n’apparaît. Lancer la première commande ci-dessous, puis cliquer sur « Actualiser les résumés ». Le type et la catégorie apparaissent. Lancer la seconde et actualiser à nouveau. La liste doit redevenir vide.

```powershell
docker compose -p lostlink-daniel -f lab/compose.yml exec -T demo python -B check_summaries.py pair
docker compose -p lostlink-daniel -f lab/compose.yml exec -T demo python -B check_summaries.py unpair
```

Ces commandes sont réservées aux deux identités fictives du laboratoire. Elles exigent une seule paire A/B. Elles permettent de tester une autorisation explicite sans exposer de commande d’attribution dans l’application. Le mode hors ligne du fichier HTML rejoue les anciens exemples et ne teste aucun droit.

Pour un contrôle automatique, partir d’un autre laboratoire vide et lancer les commandes ci-dessous. La première crée les deux fiches et le lien de démonstration. La dernière vérifie la persistance et retire ce lien. Les étapes ne modifient jamais le statut des demandes de recherche.

```powershell
docker compose -p lostlink-daniel -f lab/compose.yml exec -T demo python -B check_summaries.py create
docker compose -p lostlink-daniel -f lab/compose.yml restart demo
docker compose -p lostlink-daniel -f lab/compose.yml exec -T demo python -B check_summaries.py restart
```

Attendre LAB_CREATE_OK et LAB_RESTART_OK. Le propriétaire lit sa fiche (200), l’autre compte reçoit 404 et une ancienne session reçoit 401, y compris sur la lecture des résumés.

La base de démonstration est temporaire en mémoire. Arrêter le conteneur database, arrêter Docker Desktop ou exécuter la commande suivante efface les données de cette démonstration.

```powershell
docker compose -p lostlink-daniel -f lab/compose.yml down
```

## Test B · Après accord de l’équipe sur une base de développement

Ne jamais exécuter database/tests dans Supabase. Une seule personne vérifie les objets déjà installés. Pour la première installation de E1, suivre docs/e1/README.md. Sur la version E1 attendue, obtenir les neuf contrôles après installation. Faire relire les nouvelles migrations, puis appliquer une seule fois 002_private_images.sql, 003_report_details.sql puis 004_found_summaries.sql, dans cet ordre. Si un objet existe déjà ou si une erreur survient, conserver les données et comparer les versions. Garder lostlink_private hors des schémas exposés.

- Le pilote conserve un JPEG réduit en base. Prévoir une revue de volumétrie, de quotas, de conservation et des droits avant production. Les appels directs authentifiés à la Data API restent possibles. Les droits et les tailles sont contrôlés en base. Le décodage complet de l’image est effectué dans FastAPI. Ne pas servir directement le contenu binaire stocké. Aucun téléchargement d’image n’est activé.
- Le client ne reçoit ni jeton ni clé administrateur. Renseigner localement SUPABASE_URL et SUPABASE_PUBLISHABLE_KEY comme dans le README. Après modification de .env, reconstruire les services. Ne jamais publier le fichier .env, les cookies, les identifiants des annonces ou les indices.
- Une demande par annonce est garantie par la clé report_id. Le traitement des rapprochements reste en attente. Deux soumissions abouties sont deux annonces. Vérifier avant de réessayer après une coupure.

```powershell
git check-ignore .env
docker compose up -d --build
docker compose ps
docker compose exec -T frontend node smoke.mjs
docker compose exec -T backend python -B tests/check_isolation.py --status
```

Depuis le site http://localhost:5173, connecter un compte de test confirmé. Dans l’écran personnel, sélectionner le type et la catégorie puis remplir le formulaire de David. Effectuer d’abord les scénarios de test dans le laboratoire isolé. Pour tester directement les routes du backend en complément de l’interface, ouvrir http://localhost:8000/docs dans le même navigateur et utiliser POST /api/reports. Coller le contenu de docs/e1/lost.request.json dans data, avec DEMO74 dans description. Laisser la photo absente en décochant Send empty value si la case existe. Cliquer sur Execute une seule fois et relever le report_id localement. Pour la vérification B5, fournir l’identifiant et le marqueur à Jérémie par le canal de test de l’équipe. Les identifiants du laboratoire ne fonctionneront pas sur le projet partagé.

```powershell
docker compose exec backend python -B tests/check_isolation.py
docker compose restart backend
```

Le premier test utilise deux comptes de test distincts et confirmés. Les saisir dans le terminal interactif, jamais dans une commande ou une capture. Après redémarrage, se reconnecter puis vérifier la même fiche avec GET /api/reports/{report_id}. Refaire la manipulation avec une trouvaille, avec et sans indices. Comparer les écrans de David, les réponses et le nombre de demandes. Ajouter au bilan le commit réellement testé, la date, les codes de réponse et toute anomalie. La validation de la version commune et la revue restent à faire.

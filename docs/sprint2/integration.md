# Tester ensemble le moteur et le worker

Le 28 décembre 2026, la branche temporaire `integration/sprint2-daniel-jeremy` réunit le worker de Daniel (`609f32e`) et le moteur de Jérémie (`341b237`, qui contient `main` à `cfb54a8`). La [PR #8](https://github.com/jeremy-ouak/LostLink/pull/8) reste ouverte. La résolution du conflit dans `frontend/src/reportsApi.js` garde les deux lectures privées et la liste. Cette résolution est limitée à la branche de test.

## Ce que fait le serveur

Une annonce crée une demande. Le worker la réserve, puis cherche des annonces actives de type opposé, publiées par d’autres comptes. La première annonce seule n’entraîne aucun appel à Gemini. Le moteur [matching_engine](../../backend/matching_engine.py) calcule la clé avec `pair_key`, toujours dans l’ordre perte, version, trouvaille, version. `compare_text` compare les descriptions en hébreu sous des références temporaires.

Le serveur rejette une réponse invalide. Il attend cinq secondes après la première panne temporaire et réessaie la même demande. Il revérifie les versions avant d’enregistrer le résultat. Une proposition reste privée. Pour afficher un motif, il faut aussi l’autorisation explicite de la paire et une comparaison positive encore valable.

## 1. Préparer un labo vide

Depuis PowerShell à la racine du dépôt, sur la branche de test, utiliser le projet Docker existant. La base temporaire perd ses exemples quand elle est arrêtée ou recréée. Si vous souhaitez conserver des exemples, sauvegardez-les avant toute relance. Utilisez uniquement des comptes fictifs. Aucun autre worker ne doit traiter la file pendant le test.

```powershell
git branch --show-current
git rev-parse --short HEAD
docker compose -p lostlink-daniel -f .\lab\compose.yml up -d --build --wait
docker compose -p lostlink-daniel -f .\lab\compose.yml exec -T demo python -B check_integration.py
```

Le dernier contrôle fonctionne sans clé, avec PostgreSQL et FastAPI. Il remplace la réponse HTTP de Gemini, déclenche les deux ordres de publication et supprime seulement ses propres annonces fictives. Le résultat attendu est `J07_INTEGRATION_OFFLINE_OK 4 scenarios`. Les lignes qui contiennent `_OK` sont des résultats à lire.

Si le contrôle indique « Use an empty local lab », vérifiez que la base est vide et que les migrations 001 à 007 sont installées. Une base déjà démarrée ne rejoue pas automatiquement son initialisation. **Uniquement si les exemples du labo peuvent être effacés**, recréez ce labo avec `docker compose -p lostlink-daniel -f .\lab\compose.yml up -d --build --force-recreate --wait`, puis relancez le contrôle hors ligne. Ne touchez pas à Supabase.

## 2. Faire l’essai commun avec Jérémie

Sur le serveur de test isolé, Jérémie peut saisir sa clé au clavier dans l’invite masquée du processus temporaire. Garder le terminal interactif. La clé reste hors du navigateur, de Git et des messages. Le programme accepte aussi `GEMINI_API_KEY` déjà injectée dans le processus par le serveur.

```powershell
docker compose -p lostlink-daniel -f .\lab\compose.yml exec demo python -B check_integration.py --live --retry-first
```

Ce test utilise au maximum deux appels réels, sur des exemples de développement fictifs. Une première erreur 503 est provoquée localement avant le premier appel réseau. Après cinq secondes, le moteur fait la vraie requête avec les sessions fermées. Le second exemple commence par la trouvaille. Ajouter `--edits` pour tester aussi la modification de chaque côté, soit six appels réels maximum au total. Le test ne transmet que les descriptions prévues pour ces scénarios.

- `J07_LIVE_OK` confirme que les réponses attendues sont arrivées et que les contrôles de la base ont réussi.
- `Decision differs` indique un écart avec la réponse attendue. Conserver le scénario pour Jérémie.
- `retry` indique une panne temporaire. `failed` indique un refus ou une réponse inutilisable. Le contrôle s’arrête et nettoie ses propres exemples. En usage normal le worker conserve une demande à reprendre en base.
- Conserver le commit, l’heure, le modèle, les versions, les états et les compteurs. Ne jamais copier les secrets, les réponses brutes ou les identifiants.

## 3. Relire les résultats locaux du 28 décembre

Version du code testée `203d75b`. Python 3.12, PostgreSQL 16.2 et FastAPI en local, comptes de laboratoire et réponses Gemini contrôlées. Les [traces expurgées](integration-offline.txt) correspondent au [script de vérification](../../lab/check_integration.py). Le [protocole J07](../J07-flow.md) de Jérémie reste la référence de l’équipe.

| Exemple | Premier passage et reprise | Comparaisons / événements |
|---|---|---|
| Sac à fermeture jaune, perte puis trouvaille | Première annonce seule, proposition, puis nouvelle lecture de la demande | 1 / 1 |
| Télécommande, trouvaille puis perte | Première annonce seule, proposition, puis nouvelle lecture de la demande | 1 / 1 |
| Chaque paire positive après modification de la perte puis de la trouvaille | Versions 2/1 puis 2/2 | 2 / 2 puis 3 / 3 |
| Tablettes de tailles différentes | Réponse négative valide | 1 / 0 |
| Panne 503 provoquée sur le sac | Attente, reprise de la même demande, proposition puis relecture | 1 / 1 |

Aucune autorisation automatique. Les tests vérifient le refus hors session et depuis le compte opposé, puis l’apparition et le retrait du motif autorisé. Le site local a aussi été exercé en français et en hébreu avec une interface simulée sous jsdom et une vraie base locale.

Les suites ont réussi avec 227 tests du serveur, 73 du client web, 10 du worker, 23 du dispositif d’évaluation hors ligne et les 11 contrôles de Jérémie rejoués sur le worker. La compilation du client a réussi. Ces contrôles ne mesurent pas la précision de Gemini. Aucun appel réel effectué dans cette exécution. Docker Desktop, le service Gemini et la validation commune restent à vérifier.

## Après les essais

Gardez les deux branches de travail et la PR #8 en place. Le conflit entre la PR #8 et le `main` du 28 décembre concerne la fin de `frontend/src/reportsApi.js`. Si l’équipe décide de mettre à jour la PR #8 séparément, conserver `loadOwnReport`, `loadMyReports`, `loadReport` et leurs fonctions de validation, puis relancer les tests du client. Éviter d’importer tout le moteur dans la PR de Daniel. Décider ensemble de l’ordre des fusions après revue.

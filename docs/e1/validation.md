# E1 · Relevé des essais isolés

Version PostgreSQL 16.2. Essais exécutés avec psql, deux comptes synthétiques, des substituts locaux de Supabase Auth et des listes de référence fictives. Les scripts utilisent la migration livrée et les exemples JSON de ce dossier.

- Contrôle préalable sur les tables de test · 10 OK sur 10.
- Contrôle du schéma installé · 9 OK sur 9.
- Vérifications fonctionnelles · 37 réussites sur 37. Marqueur final E1_LOCAL_OK.
- Nouvelle tentative de migration sur cette base de test · refus attendu, puis 9 contrôles du schéma réussis.
- Empreinte SHA-256 de la migration · `5be2adee181213b28f2e01c45e95f2573e635435cfaf78e9446cb996df92e3c3`

Ce relevé concerne la base locale. Il ne valide ni le déploiement Supabase du groupe, ni les JWT réels, ni les fichiers Storage, ni les routes FastAPI, ni le lancement sous Docker. Consigner ces résultats séparément, après exécution. Aucun accord ou temps de travail d’un membre n’est présumé.

## Contrôles issus de la suite SQL

1. PASS · lookups unchanged
2. PASS · existing home lists still readable
3. PASS · anon cannot read
4. PASS · anon cannot write
5. PASS · missing user identity
6. PASS · anonymous Auth account refused
7. PASS · no caller-provided owner parameter
8. PASS · lost example matches response
9. PASS · loss saved for session owner with unknown place and time window
10. PASS · direct insert forbidden
11. PASS · direct update forbidden
12. PASS · direct deletion forbidden
13. PASS · no storage key read
14. PASS · no direct evidence read
15. PASS · blank content
16. PASS · reversed dates
17. PASS · known place needs a label
18. PASS · found object needs a place
19. PASS · unknown place must not retain an address
20. PASS · unsupported report type
21. PASS · unknown category
22. PASS · no private clue for a loss
23. PASS · another owner photo
24. PASS · unregistered photo even with text
25. PASS · no request for any rejected save
26. PASS · photo without description
27. PASS · account B cannot read A reports or requests
28. PASS · found example matches response without private clues
29. PASS · text + photo, no clues allowed with reminder
30. PASS · B sees only own requests, exact time accepted
31. PASS · A cannot fetch B report by ID
32. PASS · evidence stored separately
33. PASS · database enforces found evidence only
34. PASS · one request per saved report
35. PASS · simulated request failure
36. PASS · transaction rolled back with no orphan data
37. PASS · account removal only clears its own rows

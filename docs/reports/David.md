# Pour David · deux formulaires, une fonction

Daniel maintient le module proposé. Depuis un composant de frontend/src, importer les fonctions ci-dessous. Les exemples sont fictifs. Les exécuter sur le projet de test après connexion crée de vraies annonces de test.

```js
import { saveReport, completeClues, loadFoundSummaries } from "./reportsApi.js";

const lost = await saveReport({
  report_type: "lost", category_code: "bags", description: "Sac bleu TEST-A",
  event_start: "2026-12-16T09:00:00+02:00", event_end: "2026-12-16T11:00:00+02:00",
  location_kind: "unknown", location_label: null
});

const found = await saveReport({
  report_type: "found", category_code: "bags", description: "Sac trouvé TEST-B",
  event_start: "2026-12-16T11:30:00+02:00", location_kind: "approximate",
  location_label: "Bibliothèque"
}, inputPhoto.files[0] ?? null);

if (found.ok && found.data.needs_more_clues) {
  // Appeler après saisie et confirmation explicite du trouveur.
  // await completeClues(found.data.report_id, indiceSaisi);
}
```

- Texte ou photo ou les deux. JPEG/PNG, 3 Mio maximum, 16 mégapixels. Utiliser new Date(valeurLocale).toISOString() pour une valeur locale valide. Les catégories viennent de GET /api/categories. Fermer le bouton pendant l’envoi.
- POST /api/reports reçoit FormData avec data (JSON sérialisé) et photo facultative. Le navigateur fixe le Content-Type. Le client n’envoie jamais owner_id, statut, emplacement de fichier ni jeton. Une session B2 valide est obligatoire.
- Succès 201. Afficher « נשמר, ממתין להתאמה ». Si needs_more_clues, rappeler « יש להשלים סימנים לפני אימות הבעלות ». Une demande en attente ne signifie pas qu’une correspondance existe.
- 422 invalid_fields avec fields (description, location_label, location_kind, event_end, category_code, photo ou data). Conserver les saisies et indiquer le champ. 400/411 upload_failed ou 413 photo_too_large, redemander le fichier. 401 login_required, reconnecter. 403 forbidden, vérifier l’origine. 429 too_many_requests et 503 temporarily_unavailable, patienter. 502 ou réseau save_unconfirmed, vérifier avant de recommencer afin d’éviter un doublon.
- GET /api/reports/{report_id} donne la fiche de son auteur. Toute autre personne connectée reçoit 404. POST /api/reports/{report_id}/clues accepte un JSON avec private_clues une seule fois pour une trouvaille sans indice. 409 indique un complément déjà enregistré.
- Les réponses dans docs/e1 sont celles de la base. Pour simuler le client, utiliser les réponses HTTP ci-dessous. Afficher « Démonstration » pendant les essais hors ligne.

## D2 et D3 · Afficher le résumé renvoyé par le serveur

Exemples fictifs du POST de B avec indice, puis sans indice. Les deux créations nécessitent un HTTP 201 et un reçu cohérent. Le rappel traduit la présence d’un indice. La qualité des preuves reste à vérifier avant de restituer un objet.

~~~json
{
  "report_id": "20000000-0000-4000-8000-000000000002",
  "report_type": "found",
  "status": "pending_match",
  "match_status": "pending",
  "needs_more_clues": false,
  "summary": {"report_type": "found", "category_code": "bags"}
}
~~~

~~~json
{
  "report_id": "30000000-0000-4000-8000-000000000003",
  "report_type": "found",
  "status": "pending_match",
  "match_status": "pending",
  "needs_more_clues": true,
  "summary": {"report_type": "found", "category_code": "bags"}
}
~~~

Sur le formulaire du trouveur B, utiliser found.data.summary après found.ok. La lecture privée de sa propre trouvaille fournit le même champ. Afficher le libellé de catégorie du catalogue pour ce code. Garder la description, le lieu et le fichier dans le parcours privé.

Sur la page de la perte de A, utiliser l’identifiant de sa propre perte. Effacer les cartes à la sortie du compte, au changement de perte et en cas d’erreur. Annuler les lectures en cours à chaque changement de compte ou de fiche.

~~~js
// Dans un composant, avec un AbortController par lecture.
const result = await loadFoundSummaries(myLossId, controller.signal);
if (!controller.signal.aborted) {
  setCards(result.ok ? result.data.summaries : []);
  setError(result.ok ? null : result.code);
}
~~~

La route GET /api/reports/{loss_id}/found-summaries vérifie la session et la propriété de la perte. Une perte active sans lien renvoie HTTP 200 avec une liste vide. Pour une association explicitement autorisée, voici la réponse HTTP complète de A.

~~~json
{"summaries":[{"report_type":"found","category_code":"bags"}]}
~~~

Chaque élément contient uniquement le type et le code de catégorie. L’identifiant de la trouvaille, le nom du compte, la photo, les indices, la date, le lieu et le texte libre restent absents. La fiche privée de B renvoie toujours 404 à A.

| Réponse de lecture | Action |
| --- | --- |
| 200, liste vide | Afficher qu’aucun résumé n’est disponible pour cette perte. |
| 401 | Retour à la connexion. |
| 403, 404 ou 422 | Masquer les résultats et vérifier la requête. |
| 429, panne ou réponse incohérente | Garder les cartes masquées et permettre une nouvelle lecture manuelle. |

## Proposition à relire avec l’équipe

La migration 004 réserve les décisions d’accès à un opérateur de base habilité. Aucune attribution depuis le navigateur. Une entrée de lostlink_private.summary_grants lie deux références précises. Le retrait de la ligne révoque l’accès à la prochaine lecture. Les rapports doivent rester actifs et appartenir à des comptes différents. La création d’une demande de recherche laisse son état à pending. Aucune association n’est créée automatiquement. L’équipe doit valider ce mécanisme et désigner le responsable avant tout essai partagé. La procédure de laboratoire est dans [VERIFICATIONS.md](VERIFICATIONS.md).

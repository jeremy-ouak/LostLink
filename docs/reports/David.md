# Pour David · deux formulaires, une fonction

Daniel maintient le module proposé. Depuis un composant de frontend/src, importer les fonctions ci-dessous. Les exemples sont fictifs. Les exécuter sur le projet de test après connexion crée de vraies annonces de test.

```js
import { saveReport, completeClues } from "./reportsApi.js";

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
- Les quatre JSON dans docs/e1 permettent de simuler le formulaire hors ligne. Afficher « Démonstration » pendant ces essais. Pour les deux états de la trouvaille, supprimer private_clues et passer needs_more_clues à true dans une copie des exemples. Ne jamais afficher les indices ou l’image source dans le résumé.

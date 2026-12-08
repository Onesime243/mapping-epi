"""API partenaires (page du super-administrateur)."""

EN = {
    "API partenaires": "Partner API", "API partenaires (partage contrôlé)": "Partner API (controlled sharing)",
    "← API partenaires": "← Partner API",
    "Partage contrôlé des feuilles de la liste des cas avec une autre application":
        "Controlled sharing of the case list sheets with another application",
    "Nouvel accès API": "New API access", "Accès API": "API access", "Accès": "Access",
    "Chaque accès donne une clé à une seule application. Elle ne lit que les feuilles et les variables cochées, dans "
    "son périmètre, jusqu'à sa date d'expiration, avec au plus {n} demandes par heure. Elle ne peut rien modifier. "
    "Chaque appel est noté dans le journal ci-dessous.":
        "Each access gives a key to a single application. It only reads the ticked sheets and variables, within its "
        "scope, until its expiry date, with at most {n} requests per hour. It cannot change anything. Every call is "
        "recorded in the log below.",
    "Application": "Application", "Périmètre": "Scope", "Feuilles partagées": "Shared sheets", "Expiration": "Expiry",
    "expiration": "expiry", "Dernier usage": "Last used", "jamais": "never", "créé le {d} par {u}": "created on {d} by {u}",
    "{n} variable(s)": "{n} variable(s)", "Actif": "Active", "Suspendu": "Suspended", "Révoqué": "Revoked",
    "Expiré": "Expired", "Suspendre": "Suspend", "Réactiver": "Reactivate", "Révoquer": "Revoke",
    "Révoquer définitivement cet accès ? La clé ne fonctionnera plus jamais.":
        "Permanently revoke this access? The key will never work again.",
    "Aucun accès API : aucune application ne lit les données.": "No API access: no application reads the data.",
    "Journal des appels": "Call log", "Feuille": "Sheet", "Lignes": "Rows", "Résultat": "Result",
    "Adresse IP": "IP address", "clé inconnue": "unknown key", "Accepté": "Accepted", "Refusé": "Refused",
    "Aucun appel pour l'instant.": "No calls yet.",
    "Modifier l'accès « {n} »": "Edit access “{n}”",
    "Cochez les feuilles à partager puis, dans chacune, les variables. Rien n'est partagé par défaut : seules les "
    "variables cochées sortent. Les variables marquées « sensible » identifient un cas ou un agent : ne les cochez que "
    "si l'application en a vraiment besoin.":
        "Tick the sheets to share, then the variables in each. Nothing is shared by default: only ticked variables go "
        "out. Variables marked “sensitive” identify a case or a worker: only tick them if the application really needs them.",
    "Nom de l'application *": "Application name *", "ex. Tableau de bord OMS": "e.g. WHO dashboard",
    "Contact (structure, personne)": "Contact (organisation, person)", "Date d'expiration *": "Expiry date *",
    "Tout cocher": "Tick all", "Tout décocher": "Untick all", "Filtrer les variables…": "Filter variables…",
    "sensible": "sensitive", "variable(s) partagée(s)": "variable(s) shared", "non partagée": "not shared",
    "« _N » : une colonne par étape du parcours (date_1, date_2…), autorisées ensemble.":
        "“_N”: one column per step of the pathway (date_1, date_2…), allowed together.",
    "Enregistrer les droits": "Save permissions", "Créer l'accès et afficher la clé": "Create the access and show the key",
    "Cochez au moins une feuille et une variable à partager.": "Tick at least one sheet and one variable to share.",
    "Nom de l'application obligatoire.": "Application name is required.",
    "Date d'expiration obligatoire.": "Expiry date is required.",
    "La date d'expiration doit être dans le futur.": "The expiry date must be in the future.",
    "Province inconnue.": "Unknown province.",
    "Accès « {n} » mis à jour : la clé ne change pas.": "Access “{n}” updated: the key does not change.",
    "Accès réactivé.": "Access reactivated.",
    "Accès suspendu : la clé est refusée jusqu'à réactivation.": "Access suspended: the key is refused until reactivated.",
    "Accès révoqué définitivement.": "Access permanently revoked.",
    "Clé API créée": "API key created", "Accès « {n} » créé": "Access “{n}” created",
    "Clé API : copiez-la maintenant": "API key: copy it now",
    "Elle ne sera plus jamais affichée : le serveur n'en garde qu'une empreinte. Transmettez-la à l'équipe de "
    "l'application par un canal sûr (pas dans un groupe). Si elle est perdue ou divulguée, révoquez l'accès et créez-en "
    "un nouveau.":
        "It will never be shown again: the server only keeps a fingerprint. Send it to the application team through "
        "a secure channel (not in a group). If it is lost or disclosed, revoke the access and create a new one.",
    "Copier": "Copy", "Copiée": "Copied", "Ce que l'application peut lire": "What the application can read",
    "Fiche d'aide pour l'équipe de l'application": "Help sheet for the application team",
    "Lecture seule, en HTTPS, clé dans l'en-tête Authorization. Réponse en JSON (ou CSV avec ?format=csv). Seules les "
    "fiches complètes et enregistrées sont transmises, avec les noms de variables du classeur Excel.":
        "Read only, over HTTPS, key in the Authorization header. JSON response (or CSV with ?format=csv). Only "
        "complete, saved records are sent, with the variable names of the Excel workbook.",
    "feuilles et variables autorisées": "allowed sheets and variables", "lignes d'une feuille (JSON)": "rows of a sheet (JSON)",
    "même feuille en CSV": "same sheet as CSV",
    "Codes de réponse : 200 accepté ; 401 clé absente ou invalide ; 403 accès suspendu, révoqué, expiré ou feuille non "
    "partagée ; 404 feuille inconnue ; 429 trop de demandes (attendre une heure).":
        "Response codes: 200 accepted; 401 missing or invalid key; 403 access suspended, revoked, expired or sheet not "
        "shared; 404 unknown sheet; 429 too many requests (wait one hour).",
    "J'ai copié la clé : retour à la liste": "I copied the key: back to the list",
    "Accès révoqué.": "Access revoked.", "Accès suspendu par le super-administrateur.": "Access suspended by the super administrator.",
    "Feuille non partagée avec cette application.": "Sheet not shared with this application.",
    "Feuille inconnue.": "Unknown sheet.",
    "Clé API absente ou invalide (en-tête Authorization: Bearer mapi_…).": "Missing or invalid API key (header Authorization: Bearer mapi_…).",
    "Feuilles à partager": "Sheets to share", "variable(s) · non partagée": "variable(s) · not shared",
    "Une ligne par cas : lieu, âge, sexe, dates clés, état, contacts, risque.": "One row per case: place, age, sex, key dates, status, contacts, risk.",
    "Une ligne par cas : variables codées pour l'analyse et la modélisation.": "One row per case: coded variables for analysis and modelling.",
    "Dictionnaire : nom et description de chaque variable de la modélisation.": "Dictionary: name and description of each modelling variable.",
    "Une ligne par cas : 1 / 0 pour chaque symptôme dans chaque phase.": "One row per case: 1 / 0 for each symptom in each phase.",
    "Une ligne par cas : date, symptômes, jour et phase de chaque étape.": "One row per case: date, symptoms, day and phase of each step.",
    "Une ligne par symptôme cité : phase, date et source.": "One row per symptom reported: phase, date and source.",
    "Symptômes les plus fréquents par phase (nombre et pourcentage de cas).": "Most frequent symptoms by phase (number and percentage of cases).",
}

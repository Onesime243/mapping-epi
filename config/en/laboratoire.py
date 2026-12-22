"""Menu Laboratoire (page, diapositives, cartes, classeur Excel)."""

EN = {
        "1. Reçus": "1. Received", "2. Analysés": "2. Tested", "3. Positifs": "3. Positive", "4. En cours": "4. Pending",
    "5. Cartes": "5. Maps",
    "Dernier jour": "Last day", "30 derniers jours": "Last 30 days", "Tout": "All",
    "Tableau du jour": "Daily table", "Les quatre": "All four",
    "Analysés": "Tested", "Positifs": "Positive", "Reçus": "Received", "Testés": "Tested",
    "Analysés par province, dont positifs": "Tested by province, of which positive",
    "Analysés par site, dont positifs": "Tested by site, of which positive",
    "Attention : le total général du fichier ({a}) diffère de la somme des sites ({b}).":
        "Warning: the file's grand total ({a}) differs from the sum of the sites ({b}).",
    "Aucun nom, téléphone ni identifiant de patient.": "No patient name, phone number or identifier.",
    "Aucun échantillon analysé sur la période.": "No sample tested in the period.",
    "Aucune donnée de laboratoire : téléversez d'abord un fichier.": "No laboratory data: upload a file first.",
    "Aucune donnée de laboratoire sur la période choisie.": "No laboratory data in the selected period.",
    "Aucune donnée de laboratoire. Téléversez le tableau du jour (PDF du MSP) ou la liste linéaire pour voir les analyses.":
        "No laboratory data. Upload the daily table (Ministry of Health PDF) or the line list to see the analyses.",
    "Cartes du laboratoire {l}": "Laboratory maps {l}",
    "Catégorie :": "Category:",
    "Choisissez au moins un fichier (PDF, Excel ou CSV).": "Choose at least one file (PDF, Excel or CSV).",
    "Choisissez une catégorie pour une carte cliquable.": "Choose a category for a clickable map.",
    "Cliquez une province, puis une zone de santé, pour descendre d'un niveau.":
        "Click a province, then a health zone, to go down one level.",
    "Cliquez une zone pour le détail.": "Click an area for details.",
    "Contours : GRID3 / CIESIN, simplifiés • Source : laboratoires MVE 17 • E-Mapping DRC":
        "Boundaries: GRID3 / CIESIN, simplified • Source: EVD 17 laboratories • E-Mapping DRC",
    "Date (si absente du fichier)": "Date (if not in the file)",
    "En cours : reçus dans la période sans résultat à la fin de la période.":
        "Pending: received in the period with no result at the end of the period.",
    "Export impossible pour le moment : réessayez dans un instant.": "Export not possible right now: try again shortly.",
    "Fichier": "File", "Fichier(s)": "File(s)", "Image": "Image", "Notes": "Notes", "Par": "By", "Quand": "When",
    "Laboratoire MVE : vue d'ensemble": "EVD laboratory: overview",
    "Les noms, téléphones et adresses ne sont ni lus ni gardés ; le fichier n'est pas conservé.":
        "Names, phone numbers and addresses are neither read nor kept; the file is not stored.",
    "Liste linéaire du laboratoire (Excel ou CSV), une ligne par échantillon : date de réception, date du résultat, "
    "province, zone de santé, aire de santé, site, type (sang, swab), nouveau prélèvement ou reprélèvement, vivant ou "
    "décès, résultat. Elle remplace la précédente et prime sur les tableaux des jours qu'elle couvre.":
        "Laboratory line list (Excel or CSV), one row per sample: date received, result date, province, health zone, "
        "health area, site, type (blood, swab), new sample or resample, alive or deceased, result. It replaces the "
        "previous one and takes precedence over the tables of the days it covers.",
    "Nombre d’échantillons": "Number of samples",
    "Non précisé": "Not specified", "Province non précisée": "Province not specified",
    "Nouveau prélèvement": "New sample", "Reprélèvement": "Resample", "Reprélèvements": "Resamples",
    "Nouveau prélèvement et reprélèvement, sang et swab": "New sample and resample, blood and swab",
    "Nouveaux": "New", "Nouveaux (vivants)": "New (alive)", "Reprél.": "Resampl.",
    "Négatifs ou indéterminés": "Negative or indeterminate",
    "PDF complet": "Full PDF", "Présentation complète": "Full presentation",
    "Par aire de santé": "By health area", "Par jour": "By day", "Par province": "By province",
    
    "Positivité": "Positivity", "Positivité (%)": "Positivity (%)", "Positivité par groupe": "Positivity by group",
    "Positivité quotidienne": "Daily positivity",
    "Provinces": "Provinces",
    "RDC (provinces)": "DRC (provinces)",
    "Retirer un tableau agrégé": "Remove an aggregated table",
    "Reçus : date de réception dans la période. Analysés et positifs : date du résultat dans la période.":
        "Received: date received in the period. Tested and positive: result date in the period.",
    "Réservé aux super-administrateurs.": "Reserved for super administrators.",
    "Sang": "Blood",
    "Sang / swab : ND (non précisé dans le fichier)": "Blood / swab: ND (not specified in the file)",
    "Sang / swab non précisé dans le fichier (tableau agrégé) : ND":
        "Blood / swab not specified in the file (aggregated table): ND",
    "Sans lieu à ce niveau : {n}": "No location at this level: {n}",
    "Sites les plus concernés": "Most affected sites",
    "Source : données des laboratoires MVE 17 téléversées dans E-Mapping DRC (menu Laboratoire).":
        "Source: EVD 17 laboratory data uploaded to E-Mapping DRC (Laboratory menu).",
    "Source : laboratoires MVE 17 (données téléversées) • E-Mapping DRC":
        "Source: EVD 17 laboratories (uploaded data) • E-Mapping DRC",
    "Supprimer le tableau de ce jour ?": "Delete this day's table?",
    "Synthèse des quatre indicateurs": "Summary of the four indicators",
    "TOTAL GÉNÉRAL": "GRAND TOTAL", "Tableau MSP": "MoH table",
    "Tableau agrégé : échantillons": "Aggregated table: samples", "placés au lieu du site de": "placed at the location of the",
    "laboratoire, pas du patient.": "laboratory site, not the patient.",
    "Tableau agrégé du MSP : sang / swab non précisé ; échantillons placés au lieu du site de laboratoire.":
        "MoH aggregated table: blood / swab not specified; samples placed at the laboratory site.",
    "Tableau du {d} supprimé.": "Table of {d} deleted.",
    "Tableau « Échantillons testés le … » du MSP : PDF, Excel ou CSV, un fichier par jour. Le même jour téléversé à "
    "nouveau remplace le précédent.":
        "MoH \"Samples tested on …\" table: PDF, Excel or CSV, one file per day. Uploading the same day again replaces "
        "the previous one.",
    "Total : {n}": "Total: {n}", "Total placé : {n}": "Total mapped: {n}",
    "Totaux à vérifier pour : {s}.": "Totals to check for: {s}.",
    "Tout le rapport :": "Whole report:", "Télécharger cette vue :": "Download this view:",
    "Téléverser des données du laboratoire": "Upload laboratory data", "Téléverser et analyser": "Upload and analyse",
    "VIVANTS ET DÉCÈS, PAR TYPE D’ÉCHANTILLON": "ALIVE AND DECEASED, BY SAMPLE TYPE",
    "Vivants": "Alive",
    "Zones de santé de :": "Health zones of:", "aires de santé": "health areas", "zones de santé": "health zones",
    "analysés": "tested", "reçus": "received", "positifs": "positive", "négatifs": "negative", "en cours": "pending",
    "aucun": "none", "aucun échantillon": "no sample", "aucune donnée pour l'instant": "no data yet",
    "de": "of", "positivité": "positivity",
    "dont décès : {n}": "of which deceased: {n}",
    "du {a} au {b}": "from {a} to {b}", "le {d}": "on {d}",
    "fichier illisible.": "unreadable file.",
    "liste linéaire : {n} échantillons, du {a} au {b}": "line list: {n} samples, from {a} to {b}",
    "tableau du {d} : {k} sites, {n} échantillons": "table of {d}: {k} sites, {n} samples",
    "par aire de santé, zone de santé {z}": "by health area, health zone {z}", "par province": "by province",
    "par zone de santé, province {p}": "by health zone, province {p}",
    "positivité globale : {x}": "overall positivity: {x}",
    "{f} : liste linéaire lue ({n} échantillons, du {a} au {b}).": "{f}: line list read ({n} samples, from {a} to {b}).",
    "{f} : tableau du {d} lu ({s} sites, {n} échantillons).": "{f}: table of {d} read ({s} sites, {n} samples).",
    "{f} : {m}": "{f}: {m}", "{n} en cours": "{n} pending",
    "{n} ligne(s) sans date ignorée(s).": "{n} row(s) without a date ignored.",
    "{n} échantillons sur {j} jour(s) en base": "{n} samples over {j} day(s) stored",
    "{p}/{t} décès positifs (positivité {x})": "{p}/{t} deceased positive (positivity {x})",
    "{p}/{t} nouveaux positifs (positivité {x})": "{p}/{t} new positive (positivity {x})",
    "{p}/{t} positifs parmi les reprélèvements (positivité {x})": "{p}/{t} positive among resamples (positivity {x})",
    "Échantillons": "Samples",
    "Échantillons MVE reçus, analysés, positifs et en cours : nouveau prélèvement et reprélèvement, sang et swab, par "
    "province, zone de santé et aire de santé.":
        "EVD samples received, tested, positive and pending: new sample and resample, blood and swab, by province, "
        "health zone and health area.",
    "Échantillons analysés": "Samples tested", "Échantillons analysés par jour": "Samples tested per day",
    "Échantillons en cours": "Samples pending", "Échantillons positifs": "Positive samples",
    "Échantillons reçus": "Samples received", "Échantillons reçus {r} et analysés {a}": "Samples received {r} and tested {a}",
    "Échantillons testés {p}": "Samples tested {p}",
}

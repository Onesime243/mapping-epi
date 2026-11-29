"""E-Mapping DRC 2.0, lot 1 : dates clés, chronologie simplifiée, cascade des contacts, DHIS2, anomalies à vérifier."""

EN = {'Chronologie simplifiée': 'Simplified timeline',
 'Dates clés du cas': 'Key dates of the case',
 "Elles forment la chronologie simplifiée (aperçu à droite). Le J0 rapporté se saisit à l'étape 2 Clinique ; le J0 retenu est calculé.": 'They '
                                                                                                                                         'make '
                                                                                                                                         'up '
                                                                                                                                         'the '
                                                                                                                                         'simplified '
                                                                                                                                         'timeline '
                                                                                                                                         '(preview '
                                                                                                                                         'on '
                                                                                                                                         'the '
                                                                                                                                         'right). '
                                                                                                                                         'The '
                                                                                                                                         'reported '
                                                                                                                                         'D0 '
                                                                                                                                         'is '
                                                                                                                                         'entered '
                                                                                                                                         'in '
                                                                                                                                         'step '
                                                                                                                                         '2 '
                                                                                                                                         'Clinical; '
                                                                                                                                         'the '
                                                                                                                                         'retained '
                                                                                                                                         'D0 '
                                                                                                                                         'is '
                                                                                                                                         'calculated.',
 'J0 rapporté (début des signes)': 'Reported D0 (onset of signs)',
 'étape 2 Clinique': 'step 2 Clinical',
 'étape 1 Identité': 'step 1 Identity',
 'sans objet (pas de contact connu)': 'not applicable (no known contact)',
 'Dernière exposition connue': 'Last known exposure',
 "Date de l'alerte": 'Alert date',
 'Notification · confirmation': 'Notification · confirmation',
 'Isolement effectif': 'Actual isolation',
 'Admission au CTE': 'Admission to the ETC',
 'J0 retenu (ajusté)': 'Retained D0 (adjusted)',
 'date rapportée − {n} j (phase des premiers signes)': 'reported date − {n} d (phase of first signs)',
 'calculé après enregistrement': 'calculated after saving',
 'Signes → confirmation : {a} j (J0 rapporté)': 'Signs → confirmation: {a} d (reported D0)',
 ' / {b} j (J0 retenu)': ' / {b} d (retained D0)',
 'Confirmation → isolement : {n} j': 'Confirmation → isolation: {n} d',
 'Alerte → investigation : {n} j': 'Alert → investigation: {n} d',
 'Confirmation → admission CTE : {n} j': 'Confirmation → ETC admission: {n} d',
 'Délais calculés dès que les dates sont saisies.': 'Delays are calculated as soon as the dates are entered.',
 'Cascade des contacts et DHIS2': 'Contact cascade and DHIS2',
 'Contacts listés dans DHIS2': 'Contacts listed in DHIS2',
 'Contacts suivis dans DHIS2': 'Contacts followed up in DHIS2',
 'Nombres lus dans DHIS2, saisis à la main en attendant la connexion automatique. Même nombre ne veut pas dire mêmes personnes : un écart est à investiguer.': 'Numbers '
                                                                                                                                                               'read '
                                                                                                                                                               'in '
                                                                                                                                                               'DHIS2, '
                                                                                                                                                               'entered '
                                                                                                                                                               'by '
                                                                                                                                                               'hand '
                                                                                                                                                               'until '
                                                                                                                                                               'the '
                                                                                                                                                               'automatic '
                                                                                                                                                               'connection. '
                                                                                                                                                               'The '
                                                                                                                                                               'same '
                                                                                                                                                               'number '
                                                                                                                                                               'does '
                                                                                                                                                               'not '
                                                                                                                                                               'mean '
                                                                                                                                                               'the '
                                                                                                                                                               'same '
                                                                                                                                                               'people: '
                                                                                                                                                               'a '
                                                                                                                                                               'gap '
                                                                                                                                                               'must '
                                                                                                                                                               'be '
                                                                                                                                                               'investigated.',
 'Exposés estimés': 'Estimated exposed',
 'Listés': 'Listed',
 'Devenus symptomatiques': 'Became symptomatic',
 'Devenus confirmés': 'Became confirmed',
 'DHIS2 : {n} listés': 'DHIS2: {n} listed',
 'sous-listing potentiel, écart {e}': 'potential under-listing, gap {e}',
 '{e} contacts de plus dans DHIS2': '{e} more contacts in DHIS2',
 'concordance numérique': 'numerical agreement',
 'Listés (? = inconnu)': 'Listed (? = unknown)',
 'personnes exposées estimées ; ? = inconnu': 'estimated exposed people; ? = unknown',
 'contacts devenus symptomatiques ; ? = inconnu': 'contacts who became symptomatic; ? = unknown',
 'contacts devenus cas confirmés ; ? = inconnu': 'contacts who became confirmed cases; ? = unknown',
 'CHRONOLOGIE SIMPLIFIÉE – {cas} {maladie} | ZS {zs}': 'SIMPLIFIED TIMELINE – {cas} {maladie} | HZ {zs}',
 'Événements clés seulement · J0 rapporté et J0 retenu · axe non proportionnel au temps · le mapping garde le détail': 'Key '
                                                                                                                       'events '
                                                                                                                       'only · '
                                                                                                                       'reported '
                                                                                                                       'D0 and '
                                                                                                                       'retained '
                                                                                                                       'D0 · '
                                                                                                                       'axis not '
                                                                                                                       'proportional '
                                                                                                                       'to time '
                                                                                                                       '· the '
                                                                                                                       'mapping '
                                                                                                                       'keeps '
                                                                                                                       'the '
                                                                                                                       'detail',
 'Dernière exposition': 'Last exposure',
 'rapporté − {n} j': 'reported − {n} d',
 '{n} j après confirmation': '{n} d after confirmation',
 'J0 rapporté / J0 retenu': 'Reported D0 / retained D0',
 'depuis le J0 rapporté': 'from the reported D0',
 'Confirmation → isolement': 'Confirmation → isolation',
 'seuil 1 j : à expliquer': 'threshold 1 d: to be explained',
 'isolement non renseigné': 'isolation not documented',
 'suivis : {n}': 'followed up: {n}',
 ' · à réconcilier': ' · to reconcile',
 'admission CTE : {d}': 'ETC admission: {d}',
 'Événements clés': 'Key events',
 'Aucune date clé saisie : renseignez les dates (étapes 1 à 3).': 'No key date entered: fill in the dates (steps 1 to 3).',
 'Non renseigné : ': 'Not documented: ',
 'Cascade des contacts': 'Contact cascade',
 'chaque nombre est saisi, jamais déduit': 'each number is entered, never inferred',
 'Listés dans DHIS2': 'Listed in DHIS2',
 'Suivis dans DHIS2': 'Followed up in DHIS2',
 'Points à vérifier': 'Points to check',
 'Aucune incohérence détectée dans les dates et les nombres.': 'No inconsistency detected in the dates and numbers.',
 '… et {n} autre(s) : voir Contrôles': '… and {n} more: see Checks',
 "L'alerte précède le début des symptômes rapporté.": 'The alert precedes the reported symptom onset.',
 "L'investigation précède l'alerte.": 'The investigation precedes the alert.',
 'Isolement effectif {n} j après la confirmation (seuil 1 j) : motif à documenter.': 'Actual isolation {n} d after confirmation '
                                                                                     '(threshold 1 d): reason to be documented.',
 "L'isolement est daté avant le début des symptômes rapporté.": 'Isolation is dated before the reported symptom onset.',
 "Le décès est daté avant l'admission au CTE.": 'Death is dated before admission to the ETC.',
 "L'admission au CTE précède le début des symptômes rapporté.": 'Admission to the ETC precedes the reported symptom onset.',
 'Contradiction : admission au CTE le {a}, mais la chronologie place le CTE le {b}. Valider la bonne date.': 'Contradiction: ETC '
                                                                                                             'admission on {a}, '
                                                                                                             'but the timeline '
                                                                                                             'places the ETC on '
                                                                                                             '{b}. Validate the '
                                                                                                             'correct date.',
 "Contacts « {cat} » : plus de listés que d'exposés estimés.": 'Contacts “{cat}”: more listed than estimated exposed.',
 'Contacts « {cat} » : plus de contacts devenus symptomatiques que de listés.': 'Contacts “{cat}”: more contacts became '
                                                                                'symptomatic than were listed.',
 'Contacts « {cat} » : plus de contacts devenus confirmés que de listés.': 'Contacts “{cat}”: more contacts became confirmed '
                                                                           'than were listed.',
 "Contacts : 0 suivi saisi alors qu'une action de suivi est marquée « Fait » : à réconcilier.": 'Contacts: 0 followed up entered '
                                                                                                'while a follow-up action is '
                                                                                                'marked “Done”: to reconcile.',
 'DHIS2 : plus de contacts suivis que de listés.': 'DHIS2: more contacts followed up than listed.',
 'Contacts : {m} listés dans la fiche, {d} dans DHIS2 (sous-listing potentiel, écart {e}). Même nombre ne veut pas dire mêmes personnes.': 'Contacts: '
                                                                                                                                           '{m} '
                                                                                                                                           'listed '
                                                                                                                                           'in '
                                                                                                                                           'the '
                                                                                                                                           'record, '
                                                                                                                                           '{d} '
                                                                                                                                           'in '
                                                                                                                                           'DHIS2 '
                                                                                                                                           '(potential '
                                                                                                                                           'under-listing, '
                                                                                                                                           'gap '
                                                                                                                                           '{e}). '
                                                                                                                                           'The '
                                                                                                                                           'same '
                                                                                                                                           'number '
                                                                                                                                           'does '
                                                                                                                                           'not '
                                                                                                                                           'mean '
                                                                                                                                           'the '
                                                                                                                                           'same '
                                                                                                                                           'people.',
 'Contacts : {d} listés dans DHIS2, {m} dans la fiche ({e} de plus dans DHIS2).': 'Contacts: {d} listed in DHIS2, {m} in the '
                                                                                  'record ({e} more in DHIS2).',
 'Deux PCR négatives après le résultat positif et cas toujours « En traitement » : issue à valider par la prise en charge.': 'Two '
                                                                                                                             'negative '
                                                                                                                             'PCRs '
                                                                                                                             'after '
                                                                                                                             'the '
                                                                                                                             'positive '
                                                                                                                             'result '
                                                                                                                             'and '
                                                                                                                             'case '
                                                                                                                             'still '
                                                                                                                             '“Under '
                                                                                                                             'treatment”: '
                                                                                                                             'outcome '
                                                                                                                             'to '
                                                                                                                             'be '
                                                                                                                             'validated '
                                                                                                                             'by '
                                                                                                                             'case '
                                                                                                                             'management.',
 'Lieux peut-être identiques : « {a} » et « {b} » (fusionner ?).': 'Places possibly identical: “{a}” and “{b}” (merge?).',
 'Anomalies à vérifier': 'Anomalies to check',
 "Contrôles automatiques sur les fiches : contradictions de dates, cascade des contacts, écart avec DHIS2, issue à valider, lieux en double. Rien n'est corrigé automatiquement : ouvrez la fiche pour vérifier.": 'Automatic '
                                                                                                                                                                                                                   'checks '
                                                                                                                                                                                                                   'on '
                                                                                                                                                                                                                   'the '
                                                                                                                                                                                                                   'records: '
                                                                                                                                                                                                                   'date '
                                                                                                                                                                                                                   'contradictions, '
                                                                                                                                                                                                                   'contact '
                                                                                                                                                                                                                   'cascade, '
                                                                                                                                                                                                                   'gap '
                                                                                                                                                                                                                   'with '
                                                                                                                                                                                                                   'DHIS2, '
                                                                                                                                                                                                                   'outcome '
                                                                                                                                                                                                                   'to '
                                                                                                                                                                                                                   'validate, '
                                                                                                                                                                                                                   'duplicate '
                                                                                                                                                                                                                   'places. '
                                                                                                                                                                                                                   'Nothing '
                                                                                                                                                                                                                   'is '
                                                                                                                                                                                                                   'corrected '
                                                                                                                                                                                                                   'automatically: '
                                                                                                                                                                                                                   'open '
                                                                                                                                                                                                                   'the '
                                                                                                                                                                                                                   'record '
                                                                                                                                                                                                                   'to '
                                                                                                                                                                                                                   'check.',
 'erreur(s)': 'error(s)',
 'alerte(s)': 'warning(s)',
 'information(s)': 'information item(s)',
 'fiche(s) concernée(s)': 'record(s) concerned',
 'Gravité': 'Severity',
 'Anomalie': 'Anomaly',
 'Affichage des 60 premières anomalies sur': 'Showing the first 60 anomalies out of',
 'Aucune anomalie détectée.': 'No anomaly detected.',
 'JJ/MM/AAAA : alerte remontée (structure, communauté, RECO)': 'DD/MM/YYYY: alert raised (facility, community, CHW)',
 "Date d'isolement effectif": 'Actual isolation date',
 'JJ/MM/AAAA : isolement réel du cas': 'DD/MM/YYYY: actual isolation of the case',
 "Date d'admission au CTE": 'ETC admission date',
 'JJ/MM/AAAA : admission au CTE / CTI': 'DD/MM/YYYY: admission to the ETC / ITC',
 'Nombre lu dans DHIS2 ; vide si inconnu': 'Number read in DHIS2; empty if unknown',
 'Exposés estimés (? si inconnu)': 'Estimated exposed (? if unknown)',
 'Personnes exposées estimées': 'Estimated exposed people',
 'Nombre de contacts listés ou ?': 'Number of listed contacts or ?',
 'Devenus symptomatiques (? si inconnu)': 'Became symptomatic (? if unknown)',
 'Contacts devenus symptomatiques': 'Contacts who became symptomatic',
 'Devenus confirmés (? si inconnu)': 'Became confirmed (? if unknown)',
 'Contacts devenus cas confirmés': 'Contacts who became confirmed cases'}

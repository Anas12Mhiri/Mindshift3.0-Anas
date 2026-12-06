# LABIB — prototype frontend

Routeur de LLM sensible à l'environnement : choisir **la plus petite intelligence nécessaire** pour chaque requête.
Hackathon MindShift 3.0 — HTML5, CSS3, JavaScript natif. Aucun framework, aucune dépendance, aucun backend.

## Lancer le projet

### Avec VS Code et Live Server (recommandé)
1. Ouvrir le dossier `labib` dans VS Code (`Fichier → Ouvrir le dossier…`).
2. Installer l'extension **Live Server** (Ritwick Dey) depuis l'onglet Extensions.
3. Clic droit sur `index.html` → **Open with Live Server**.
4. Le navigateur s'ouvre sur `http://127.0.0.1:5500/index.html`. Le bouton **Try LABIB** mène au tableau de bord (`app.html`).

### Sans installation
Double-cliquer sur `index.html` : tout fonctionne aussi en ouvrant le fichier directement.

## Structure

```
labib/
├── index.html        Page d'accueil (hero, problème, solution, bénéfices, fonctionnement, CTA)
├── app.html          Tableau de bord : barre latérale + 7 vues
├── styles.css        Système de design complet (couleurs, composants, responsive)
├── data.js           Données extraites du dataset MindShift 3.0 nettoyé (généré)
├── charts.js         Mini-bibliothèque de graphiques SVG (courbes, anneau, barres)
├── script.js         Logique : routage, Guardian, analytics, budgets, simulateur, réglages
├── landing.js        Animations de la page d'accueil (dont l'inclinaison de Labib)
├── hero3d.js         Planète 3D du hero (three.js via CDN, repli CSS hors ligne)
└── assets/           Mascotte (labib.png), icône (labib-head.png), favicon
```

## Hero 3D (page d'accueil)
- **Anneau de mots** (ENERGY · CARBON · WATER · QUALITY · CHOICE) qui tourne en 3D, en CSS pur.
- **Green Planet** : planète 3D procédurale aux couleurs de Labib (océans bleus, continents verts, côtes sable). Des arcs lumineux représentent les requêtes routées : vert = local, bleu = modèle moyen en datacenter, brun = modèle puissant. Un anneau de particules figure le flux de requêtes. Le tout est dessiné avec three.js chargé depuis le CDN jsDelivr. **Une connexion Internet est nécessaire** ; sans elle, un orbe CSS le remplace automatiquement.
- **Labib en relief** : l'image fournie, empilée en plusieurs couches pour donner de l'épaisseur. Elle s'incline vers la souris et se balance seule quand la souris est ailleurs. Ce n'est pas un modèle 3D.
- Les animations se mettent en pause hors écran et respectent le réglage « réduire les animations » du système.

## Navigation
`app.html#overview` · `#router` · `#guardian` · `#analytics` · `#budget` · `#whatif` · `#settings`
La navigation utilise le hash de l'URL : chaque vue a son lien direct, et les boutons précédent/suivant du navigateur fonctionnent.

## D'où viennent les chiffres

| Élément | Source | Étiquette dans l'interface |
|---|---|---|
| Énergie, carbone, eau par modèle et longueur de réponse | Dataset MindShift 3.0 nettoyé, médianes des mesures uniques (sept. 2025 → mai 2026) | « Dataset estimate » |
| Scores de qualité (LiveCodeBench, GPQA, IFBench) et latences | Même dataset | — |
| Niveaux Light / Medium / Reasoning / Powerful | Clustering K-Means de 70 modèles (énergie, latence, débit, code, raisonnement) | « Tier factors from the dataset » |
| Trafic, budgets, scores de qualité du Guardian | **Simulés** (générateur à graine fixe) | « Demo » |

- Aucune API de LLM n'est appelée.
- Les impacts du dataset sont des **estimations modélisées**, pas des mesures au compteur.
- Pour les modèles exécutables en local (Llama 3.1 8B, Llama 3.2 3B), l'impact affiché est la valeur cloud du dataset, utilisée comme approximation. La consommation locale réelle doit être mesurée.

## Logique du Smart Router (résumé)
1. **Complexité** (0–100) : base selon la catégorie + longueur du texte + présence de code ou de maths + indices de raisonnement − indices de tâche simple. Low < 35 ≤ Medium < 62 ≤ High.
2. **Barre de qualité** : High → seuil des réglages (70 % par défaut) du meilleur score disponible sur le benchmark de la tâche ; Medium → 20 points de moins ; Low → modèles rapides uniquement (premier token ≤ 3 s).
3. **Choix** : parmi les modèles éligibles, le plus faible en CO₂e (priorité « Lowest footprint »), ou un compromis empreinte/latence, ou la meilleure qualité.
4. **Comparaison** avec un modèle de référence fort (GPT-5 *high* par défaut, modifiable dans Settings).

## Labib — statut animé (Smart Router)
Sous le formulaire, Labib montre en direct où la requête est traitée :

| État | Quand | Ce que fait Labib |
|---|---|---|
| Ready | En attente | Respire doucement |
| Analyzing | Pendant l'analyse | Penche la tête, bulle de pensée |
| Local | Modèle exécutable en local choisi | Se tourne vers « Your PC », court, faisceau vert |
| Datacenter | Modèle cloud choisi | Se tourne vers « Datacenter », court, faisceau bleu |
| Done | 2,4 s après | Saute, feuilles de célébration, affiche l'économie de CO₂e |
| Budget alert | Aperçu uniquement | Tremble, pâlit, goutte de sueur |

C'est l'image fournie (`assets/labib.png`), animée uniquement en CSS. Les puces « Preview a state » permettent de montrer chaque état au jury.

## Mettre à jour les données
`data.js` est généré à partir du dataset nettoyé. Pour l'actualiser, relancer le script d'extraction du notebook d'analyse, puis remplacer le fichier.

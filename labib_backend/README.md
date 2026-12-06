# LABIB backend

FastAPI routes LLM requests to Ollama, FreeToken, or an OpenAI-compatible cloud API. The cluster catalog constrains the initial model search. LABIB checks the answer and records the impact of both attempts when it escalates.

## Run locally

From the repository root, use Python 3.14 and the dependency versions used by the exported clustering model.

```bash
python3 -m venv .venv
source .venv/bin/activate
cd labib_backend
python -m pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```

On Windows PowerShell, use `py -3.14 -m venv .venv`, `.venv\Scripts\Activate.ps1` and `Copy-Item .env.example .env` for the corresponding steps.

Open the Swagger UI at <http://127.0.0.1:8000/docs>. Enable **Live backend** in the Smart Router. Use **Settings → Backend URL** if the API is running at a different address. The default URL is `http://127.0.0.1:8000/api/v1`.

To serve the frontend, run this from the repository root in a second terminal, then open <http://127.0.0.1:5500/app.html>.

```bash
python3 -m http.server 5500 --bind 127.0.0.1 --directory frontend
```

With VS Code Live Server, open `frontend/` as the workspace and select **Open with Live Server** on `app.html`. If Live Server serves the repository root, use <http://127.0.0.1:5500/frontend/app.html>. You can also double-click `frontend/app.html`. The default `CORS_ORIGINS` accepts both the Live Server origin and the `null` origin used by `file://`.

### Ollama

In a separate terminal, start Ollama if its service is stopped, then pull the default model.

```bash
ollama serve
```

```bash
ollama pull llama3.1:8b
```

Use `LOCAL_ENGINE=ollama` and `OLLAMA_DEFAULT_MODEL=llama3.1:8b` in `.env`. Change `OLLAMA_BASE_URL` if necessary.

### FreeToken

Start FreeToken with your local NVIDIA GPU and set these values in `.env`. Use the port and model name shown by FreeToken.

```dotenv
LOCAL_ENGINE=freetoken
FREETOKEN_BASE_URL=http://127.0.0.1:<port>/v1
FREETOKEN_MODEL=<loaded-model>
```

`FREETOKEN_REFERENCE_VARIANT` can supply a matching dataset reference. For an unmapped model, LABIB uses the C1 median as its initial profile, then classifies the run when the GPU meter and the provider supply usable energy, first-token latency, and throughput. Classification uses the C1 intelligence-index median from the training reference scenario. Its value and origin appear in `routing.cluster_classification`. The execution tier stays `light`, and `routing.cluster_id` and `routing.cluster_label` give the measured classification when available.

### Cloud

Set `CLOUD_API_KEY` in your local `.env`. Set `CLOUD_BASE_URL` for another OpenAI-compatible provider. `CLOUD_MODEL_MAP` maps dataset variants to provider model IDs and optional `reasoning_effort`. The bundled mapping uses OpenAI model IDs.

### Clustering and storage

The backend loads the files below from `data/`. To refresh them, regenerate the exports in `outputs/` and copy all five from the same notebook run. [Clustering notebook](../notebooks/02_clustering_and_analysis.ipynb)

- `model_profiles.csv` and `cluster_profiles.csv` supply the scenario-level estimates and cluster medians.
- `clustering_preprocessing.joblib` and `clustering_model.joblib` apply the fitted transformation and clustering. The input columns are energy in Wh, Artificial Analysis Intelligence Index, first-answer-token latency in seconds, and tokens per second, in that order.
- `cluster_assignments.csv` supplies the reference profiles for centroid prediction when the estimator has no `predict` method.

`ALLOWED_CLUSTERS` takes a JSON object keyed by complexity. Defaults are low → C1/C2, medium → C2/C3, and high → C3/C4. LABIB searches the allowed clusters first, ranks qualifying cloud models by the selected priority, and gives local execution priority when C1 is eligible. It widens toward the next higher cluster first, then checks lower clusters when needed. Unassigned cloud profiles remain visible in the catalog with a null tier. The route response reports the initial cluster set, the expanded search, and the reason for each change.

The API returns Wh, gCO₂e, and mL with measured, dataset, or cluster sources. GPU measurements cover the GPU only and use dataset or configured conversion factors for carbon and water. A local GPU measurement requires `nvidia-smi` and at least two samples. FreeToken also needs to return streaming usage to give a measured throughput. The Quality Guardian reports technical response checks. `QUALITY_THRESHOLD_PCT` and `BASELINE_MODEL` set the live benchmark policy and reference model on the server.

SQLite adds missing routing columns at startup. Point `DATABASE_URL` at your existing database to keep its history, for example `sqlite:////absolute/path/to/backend/labib.db` if upgrading an earlier checkout. Older requests keep their original values, with unavailable baseline energy and water shown as null in history and tracked in `baseline_counts` in summaries by day. Analytics and the budget use UTC calendar dates. Budget limits persist in SQLite, and the budget tracks the current calendar month's usage.

## API

| Method | Path under `/api/v1` | Data |
| --- | --- | --- |
| GET | `/health` · `/models` | Provider availability and clustering model status |
| GET | `/catalog?length=1000` · `/clusters` | Profiles, cluster labels, tiers, and impact estimates |
| POST | `/clusters/classify` | Classify a four-feature input, with C1 median intelligence for a null index |
| POST | `/route` | Decision, answer, Quality Guardian, and impact. Set `dry_run: true` for a decision without generation or a history entry |
| GET | `/analytics/summary` · `/analytics/history` | All-time totals and individual requests |
| GET | `/analytics/timeseries?days=30&model=all` | Daily totals and baselines, with 7-, 14-, or 30-day windows |
| GET | `/analytics/model-usage?days=30` · `/analytics/models` | Tier counts, local share, and previously executed models |
| GET / PUT | `/budget` | Monthly limits, usage, projection, and status |
| POST | `/simulator` | Mix impact and per-cluster factors for a reply of 300, 1,000, 1,500, or 2,000 tokens |

## Verify without model credentials

Run the test suite from `labib_backend/`.

```bash
pytest -q
```

For a browser check, start the fake Ollama and cloud endpoints in one terminal.

```bash
uvicorn tests.fake_engines:app --port 9100
```

In another terminal, run the API from `labib_backend/` with a fresh test database. These variables override any local `.env` values for this invocation.

```bash
DATABASE_URL=sqlite:///./labib-demo.db LOCAL_ENGINE=ollama OLLAMA_DEFAULT_MODEL=llama3.1:8b \
  OLLAMA_BASE_URL=http://127.0.0.1:9100 CLOUD_BASE_URL=http://127.0.0.1:9100/v1 \
  CLOUD_API_KEY=test MEASURE_GPU_ENERGY=false uvicorn app.main:app --reload
```

- [ ] Open the dashboard with Live Server, enable **Live backend**, and verify that an empty database shows zero usage and no recent routing rows.
- [ ] Route `Translate hello into French.` and confirm that Labib shows the local model's tier and cluster label. Route `Translate FAILME into French.` and confirm that the Guardian shows the retry, the final score and threshold, and the real checks under **My last router run**. Select a ready-made scenario and confirm its simulated score.
- [ ] Open Overview and confirm the two requests, tier usage, and the backend's recent routing rows. Open Impact Analytics and change the range, metric, and model filter. Confirm the filter lists the actual executed model IDs and the footprint chart shows catalog values.
- [ ] Open Eco-Budget. Save `1.25` kWh, `2.5` kg CO₂e, and `3.75` L. Check that `GET /api/v1/budget` reports limits of `1250` Wh, `2500` gCO₂e, and `3750` mL. Reload the view and check that the form and projection still show the converted values.
- [ ] Open What-if, move a slider, change request volume, and switch the comparison tier. Confirm that the shares total 100% and the charts and formula use the returned cluster factors.
- [ ] Repeat with `frontend/app.html` opened as a `file://` URL, including the live budget save.
- [ ] Stop the API with live mode selected. Revisit every view and submit a router prompt. Confirm the existing **Backend unreachable — showing simulation** toast and that the simulated views remain usable. Select **Simulation** on the router and check the demo traffic and presets.

## Estimation de consommation

### Architecture et utilisation

Le Smart Router utilise FastAPI et les fournisseurs habituels. Avec l’en-tête `Accept: application/x-ndjson`, `POST /api/v1/route` envoie le modèle sélectionné avant d’envoyer le résultat du chat. Le navigateur lance alors `POST /api/estimate` en parallèle de la génération. Les clients existants peuvent continuer à recevoir une seule réponse JSON sur `/api/v1/route`. Le test navigateur vérifie que la notification apparaît en moins de 500 ms pendant une exécution locale de test qui dure une seconde.

La notification se ferme après huit secondes, avec une pause pendant le survol ou la navigation au clavier. **En savoir plus** ouvre le détail et le graphique des familles. Le compteur additionne les estimations des requêtes live terminées dans l’onglet. Si le routeur essaie un deuxième modèle, les deux consommations sont additionnées et le badge affiche la famille du modèle final. La fourchette est disponible pour une prédiction unique. En simulation, les valeurs de démonstration sont identifiées dans le panneau et le compteur live conserve son total.

`make run` lance FastAPI et le frontend statique depuis la racine du dépôt. `make run DEMO=1` ajoute les deux fournisseurs de test et utilise `labib-demo.db`. Ces commandes utilisent les ports 8000 pour l’API et 5500 pour le frontend. Le mode démo utilise aussi le port 9100. Si Live Server occupe déjà le port 5500, vous pouvez réutiliser son URL et démarrer FastAPI séparément. `make run FRONTEND_PORT=3000` utilise l’autre origine locale prévue dans `CORS_ORIGINS`.

| Méthode | Chemin | Résultat |
| --- | --- | --- |
| POST | `/api/estimate` | `prompt` et `model_variant` en entrée. Énergie en Wh, eau en mL, carbone en gCO₂e, fourchette, tokens comptés et utilisés, famille, suggestion éventuelle et source en sortie |
| GET | `/api/health` | Disponibilité du modèle d’énergie, du comptage et du regroupement |
| GET | `/api/model-info` | Version, métriques d’évaluation et points de référence pour le graphique |

Les prompts vides et les entrées de plus de 20 000 caractères donnent une erreur de validation. La limite de débit s’applique à `/api/estimate` par adresse et par processus. `ESTIMATE_RATE_LIMIT`, `ESTIMATE_TIMEOUT_MS`, `ESTIMATE_WORKERS` et `CORS_ORIGINS` se règlent dans `.env`. Le délai de calcul est de 250 ms par défaut, partagé entre le comptage et le modèle. Le catalogue prend le relais si le modèle est absent, occupé ou en échec. Si l’API d’estimation est indisponible, le chat se poursuit et l’interface affiche l’estimation de référence disponible dans la réponse du routeur.

Le backend actif traite le prompt en mémoire le temps de l’appel. SQLite et le stockage navigateur conservent les métadonnées et les totaux. Une migration vide les anciens aperçus de prompt dans SQLite et le navigateur retire les textes de ses anciennes entrées lors du chargement. Les fournisseurs reçoivent le texte nécessaire à la génération et appliquent leurs propres règles de conservation.

### Hypothèses d’entraînement

- `outputs/environmental_dataset_clean.csv` est la source d’entraînement. Elle contient les noms d’origine des colonnes et les 59 926 observations. Après exclusion des mesures figées et des valeurs environnementales imputées, 37 450 observations et 92 variantes restent. `environmental_dataset_ml_ready.csv` reste un export d’analyse.
- `Query Length` désigne les tokens d’entrée dans le notebook de regroupement. Le service utilise le vocabulaire local `cl100k_base` de tiktoken, avec `ceil(caractères / 4)` en repli. Ce comptage est commun aux fournisseurs et peut différer du leur. Les seules longueurs observées sont 300, 1 000, 1 500 et 2 000 tokens. Les valeurs hors de cette plage sont bornées et signalées. À l’intérieur, les arbres et les profils de référence donnent des estimations par paliers.
- La cible est le log10 de l’énergie en Wh. Les variables sont la longueur, la taille ordinale, l’indicateur de raisonnement, la fenêtre de contexte, l’Intelligence Index, l’hébergeur, le matériel, le PUE, le CIF et les deux WUE. `Is Reasoning` provient du temps de réponse dans les données. La comparaison « avec latence » ajoute les médianes de latence et de débit à 1 000 tokens, issues de `cluster_assignments.csv`. Ces valeurs sont traitées comme des mesures de référence connues au moment de l’inférence. Les dates, les indicateurs de qualité, les identifiants de variante et les mesures d’impact sont exclus des variables explicatives.
- La validation externe utilise quatre plis `GroupKFold` par variante. Les réglages Random Forest et XGBoost utilisent trois plis groupés à l’intérieur de chaque pli externe. La variante GPT‑5 (high) est réservée au test de généralisation avant le réentraînement de déploiement. Les paramètres retenus sont ensuite réentraînés sur toutes les observations admissibles. Les erreurs sont pondérées par observation.
- Le carbone vaut énergie × CIF du profil, avec médiane d’hébergeur si nécessaire. L’eau vaut énergie × intensité hydrique médiane de l’hébergeur, calculée sur l’entraînement final. Les maximums d’écart absolu pour ces identités valent environ 6,0 × 10⁻⁹ gCO₂e et 5,7 × 10⁻¹⁴ mL sur les observations retenues. Les intensités par hébergeur vont de 1,375 mL/Wh pour Google à 6,961 mL/Wh pour DeepSeek.
- Les familles proviennent du K‑Means déjà entraîné sur les profils à 1 000 tokens. Les résultats contiennent 72 affectations et 20 variantes sans Intelligence Index affichées comme **Non classé**. `data/footprint_families.json` fournit les noms et descriptions. C3 présente un débit médian élevé après un délai plus long avant le premier token. La suggestion prend une famille dont l’énergie médiane de référence est plus faible, puis utilise la couche de Pareto et le rang pour une même longueur. Le pourcentage compare les deux profils du catalogue, et la suggestion reste informative.
- L’équivalence utilise une ampoule de 8 W et `minutes = Wh × 60 / 8`. La constante et les textes français sont dans `frontend/footprint-config.js`, qui accepte d’autres langues. [Fiche Philips CorePro 8 W](https://www.assets.lighting.philips.com/is/content/PhilipsLighting/fp929001162232-pss-global)

### Résultats et limites

| Modèle | MAE log10 sans latence et débit | MAE log10 avec latence et débit |
| --- | ---: | ---: |
| Ridge | 0,272 | 0,155 |
| Random Forest | 0,246 | 0,188 |
| XGBoost | 0,216 | 0,160 |

XGBoost avec les deux mesures est le meilleur des deux modèles d’arbres évalués sur la MAE et donne une erreur relative médiane de 26,0 %. Ridge obtient la meilleure MAE globale. L’ajout des mesures de vitesse baisse la MAE de XGBoost de 0,056. L’évaluation de GPT‑5 (high) gardé à part donne 47,8 % d’erreur relative médiane et un R² de −2,80. Cette variante montre les limites de la généralisation à un nouveau profil.

À 1 000 tokens, les prédictions de déploiement valent 0,176 Wh pour Llama 3.1 8B et 18,15 Wh pour GPT‑5 (high). Les médianes de référence valent respectivement 0,166 et 21,37 Wh. La fourchette utilise les quantiles 10 % et 90 % des résidus hors pli en log10. Sa couverture est empirique et dépend de la représentativité des profils. Le calcul s’appuie sur des mesures d’inférence en centre de données, y compris pour l’exemple Llama. Pour une machine locale, le détail de routage continue d’indiquer séparément la mesure GPU disponible. La longueur de la réponse, la charge réelle du centre et la consommation matérielle complète de la machine restent des sources de variation.

`make train` régénère `models/impact_model.joblib`, [metrics.json](models/metrics.json) et [feature_importance.png](models/feature_importance.png) avec la graine 42. `make test` lance les tests pytest et Playwright. Le binaire Chromium peut être choisi avec `PLAYWRIGHT_CHROMIUM_EXECUTABLE`. En l’absence de Chromium ou Chrome installé, exécutez `.venv/bin/python -m playwright install chromium` depuis la racine.

Les fichiers joblib sont des artefacts de confiance. Le service vérifie leur chemin dans le projet et leur SHA‑256 avant chargement. Après une nouvelle exportation du regroupement, recopiez les CSV et les deux fichiers joblib ensemble. Actualisez `data/clustering_checksums.json` avec les empreintes SHA‑256 des fichiers produits par votre projet. Le script d’entraînement enregistre l’empreinte de son propre modèle dans `metrics.json`. Le vocabulaire tiktoken de `data/cl100k_base.tiktoken` utilise l’empreinte publiée par tiktoken et se charge sans appel réseau.

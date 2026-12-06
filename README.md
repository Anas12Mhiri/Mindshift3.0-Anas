Lien de drive :https://drive.google.com/drive/folders/1ap3xPZZWL9PEyFQ-FgSwm-_CSsJIVVz2?hl=fr&fbclid=c

# LABIB · MindShift 3.0

LABIB choisit un modèle de langage local ou hébergé selon la difficulté de la requête. Après l’envoi, il affiche une estimation de l’énergie et de l’eau, la famille du modèle et une piste pour réduire la consommation.

## Démarrer

Depuis la racine du dépôt, avec Python 3.14 et Make.

```bash
python3.14 -m venv .venv
.venv/bin/python -m pip install -r labib_backend/requirements.txt
test -f labib_backend/.env || cp labib_backend/.env.example labib_backend/.env
make run DEMO=1
```

Ouvrez <http://127.0.0.1:5500/app.html#router>, sélectionnez **Live backend**, puis envoyez un prompt. Le mode `DEMO=1` démarre les fournisseurs de test avec une base séparée. Pour connecter Ollama, FreeToken ou le fournisseur cloud de votre choix, configurez `labib_backend/.env` et lancez `make run`.

```bash
make train
make test
```

Playwright utilise Chromium ou Chrome si disponible. Sinon, installez son navigateur avec `.venv/bin/python -m playwright install chromium`. Les métriques prêtes à présenter et l’importance des variables se trouvent dans [metrics.json](labib_backend/models/metrics.json) et [feature_importance.png](labib_backend/models/feature_importance.png). Les hypothèses, les limites et la configuration sont décrites dans le [README du backend](labib_backend/README.md).
# LABIB — Backend (FastAPI)

Routeur de LLM **local / datacenter** piloté par le **catalogue du clustering** (`outputs/model_profiles.csv`).
Pour chaque requête : analyse → choix du lieu d'exécution et du modèle adéquat → exécution réelle
(Ollama, FreeToken ou API cloud) → Quality Guardian (escalade si besoin) → impact environnemental avec sa source.

## 1. Installation
```bash
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/bin/activate       # macOS / Linux
pip install -r requirements.txt
copy .env.example .env             # Windows  (cp sous macOS / Linux)
```
Le dossier `data/` contient une copie de `outputs/model_profiles.csv` et `outputs/cluster_profiles.csv`.
Si vous relancez le clustering, recopiez ces deux fichiers.

## 2. Moteur local (au choix)
**Ollama** (Windows, Mac, Linux ; carte graphique non obligatoire)
```bash
ollama pull llama3.1:8b      # modèle présent dans le dataset → comparaison « même modèle »
ollama serve
```
**FreeToken** (carte NVIDIA RTX 30/40/50) : lancez FreeToken, puis dans `.env` :
```
LOCAL_ENGINE=freetoken
FREETOKEN_BASE_URL=http://127.0.0.1:<port>/v1   # le port affiché par FreeToken
FREETOKEN_MODEL=<nom du modèle chargé>
```
FreeToken expose une API compatible OpenAI : LABIB l'appelle comme n'importe quel fournisseur.

## 3. Cloud (facultatif)
Renseignez `CLOUD_API_KEY` (et `CLOUD_BASE_URL` pour un autre fournisseur compatible OpenAI).
`CLOUD_MODEL_MAP` relie les variantes du dataset aux modèles du fournisseur (valeurs par défaut pour OpenAI,
à vérifier selon votre compte), avec le niveau de raisonnement quand il existe.

## 4. Lancer
```bash
uvicorn app.main:app --reload
```
- Documentation interactive : http://127.0.0.1:8000/docs
- Dans le frontend : Smart Router → bouton **Live backend**.

## 5. Comment LABIB décide
1. **Analyse** (`services/analysis.py`) : type de tâche, complexité 0-100 avec ses signaux,
   longueur de réponse attendue (300 / 1000 / 1500 / 2000 tokens), barre de qualité
   = % du meilleur score disponible sur le benchmark de la tâche (code → LiveCodeBench,
   raisonnement → GPQA, autres → IFBench).
2. **Décision** (`services/decision.py`) sur le catalogue du clustering :
   - modèles éligibles : rapides sans réflexion pour une tâche simple, sinon score ≥ barre ;
   - **local** si la tâche est simple ou si le modèle local passe la barre ;
   - sinon **datacenter** : modèle exécutable le plus sobre qui passe la barre ;
   - le « modèle idéal » de tout le catalogue est aussi renvoyé, pour la transparence.
3. **Exécution** (`services/providers.py`) avec **mesure réelle de l'énergie GPU** en local
   (`services/measure.py`, via `nvidia-smi`, GPU seul).
4. **Quality Guardian** (`services/quality.py`) : contrôles adaptés à la tâche ; une escalade
   vers un modèle cloud plus fort si la réponse échoue.
5. **Impact** (`services/impact.py`), toujours avec sa source :
   `measured_gpu` · `dataset_profile` · `dataset_proxy` · `cluster_proxy`,
   et comparaison avec la référence `BASELINE_MODEL` (GPT-5 high par défaut).

`dry_run: true` dans `/route` renvoie la décision et l'impact estimé sans appeler de LLM :
utile pour une démo sans moteur.

## 6. Endpoints
| Méthode | Chemin | Rôle |
|---|---|---|
| GET | `/api/v1/health` | État : moteur local, cloud, mesure GPU, taille du catalogue |
| GET | `/api/v1/models` | Modèles locaux installés, correspondances dataset, modèles cloud exécutables |
| GET | `/api/v1/catalog?length=1000` | Profils du clustering (énergie, carbone, eau, scores, cluster) |
| GET | `/api/v1/clusters` | Profils médians des clusters |
| POST | `/api/v1/route` | Analyse + routage + exécution + contrôle + impact |
| GET | `/api/v1/analytics/summary` · `/history` | Totaux, part locale, carbone évité, historique |
| GET / PUT | `/api/v1/budget` | Éco-budget avec alertes à 80 % |
| POST | `/api/v1/simulator` | Simulation de répartition, coefficients = médianes des clusters |

## 7. Tests sans LLM
`tests/fake_engines.py` imite Ollama et une API compatible OpenAI :
```bash
uvicorn tests.fake_engines:app --port 9100
# puis dans .env : OLLAMA_BASE_URL=http://127.0.0.1:9100 ; CLOUD_BASE_URL=http://127.0.0.1:9100/v1 ; CLOUD_API_KEY=test
```

## 8. Limites
- L'analyse de complexité est une heuristique explicable, pas un classifieur entraîné.
- Le Quality Guardian détecte les réponses manifestement insuffisantes ; il ne vérifie pas la vérité.
- Les valeurs du dataset sont des estimations médianes, pas des mesures de chaque requête.
- La mesure GPU ne couvre pas le CPU ni la RAM ; le carbone local utilise un facteur de conversion.
- Si la base `labib.db` d'une ancienne version existe, supprimez-la (le schéma a changé).


# ECO-ROUTE Backend (FastAPI)

Backend MVP pour un routeur LLM local/cloud avec suivi environnemental.

## 1. Prérequis
- Python 3.10+
- (Optionnel) Ollama installé et démarré pour l'exécution locale.
- (Optionnel) Une clé API pour un fournisseur Cloud compatible OpenAI.

## 2. Installation
```bash
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS/Linux
source .venv/bin/activate

pip install -r requirements.txt
copy .env.example .env   # Windows
# cp .env.example .env   # macOS/Linux
```
Modifiez `.env` selon votre configuration.

## 3. Lancer Ollama (optionnel)
Installez Ollama, puis :
```bash
ollama pull qwen2.5:3b
ollama serve
```
Vérifiez que `OLLAMA_DEFAULT_MODEL` dans `.env` correspond au modèle installé.

## 4. Lancer le backend
Depuis le dossier `eco_route_backend` :
```bash
uvicorn app.main:app --reload
```
- API : http://127.0.0.1:8000
- Documentation interactive : http://127.0.0.1:8000/docs
- Health : http://127.0.0.1:8000/api/v1/health

## 5. Connecter le frontend
En JavaScript :
```js
const response = await fetch("http://127.0.0.1:8000/api/v1/route", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    prompt: "Résume ce paragraphe en trois phrases.",
    task_type: "summarization",
    execution_preference: "auto"
  })
});
const result = await response.json();
```
`execution_preference` accepte `auto`, `local` ou `cloud`.

## 6. Dataset environnemental
Le backend peut lire un CSV via `DATASET_PATH`. Il essaie de reconnaître les colonnes :
- `Model`
- `length` (facultatif)
- `Mean Combined Energy (Wh)`
- `Mean Combined Carbon (gCO2e)`
- `Mean Combined Water (Site & Source, mL)`
- `tokens/s` (facultatif)

Les valeurs du dataset sont des estimations de référence. Elles ne représentent pas une mesure électrique exacte de chaque requête. Si aucune ligne correspondante n'est trouvée, le backend renvoie une estimation de démonstration explicitement marquée comme telle.

## 7. Endpoints principaux
- `GET /api/v1/health`
- `GET /api/v1/models`
- `POST /api/v1/route`
- `GET /api/v1/analytics/summary`
- `GET /api/v1/analytics/history`
- `GET /api/v1/budget`
- `PUT /api/v1/budget`
- `POST /api/v1/simulator`

## 8. Limites importantes du MVP
- L'analyse de complexité est heuristique, pas un classifieur entraîné.
- Le Quality Guardian effectue des contrôles simples (réponse vide, longueur, structure). Ce n'est pas une preuve de vérité ou de correction.
- L'impact environnemental est estimé à partir du CSV si une correspondance est disponible, sinon par des valeurs de démonstration. Ne présentez pas ces valeurs comme des mesures physiques.
- Le fallback cloud nécessite une clé API et un fournisseur compatible OpenAI Chat Completions.

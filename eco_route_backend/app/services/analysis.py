import re

TASK_KEYWORDS = {
    "coding": ["code", "python", "javascript", "bug", "debug", "fonction", "algorithm", "sql", "api"],
    "summarization": ["résume", "resume", "résumé", "summarize", "summary", "synthèse", "summarise"],
    "translation": ["traduis", "traduire", "translation", "translate", "en anglais", "en français"],
    "reasoning": ["démontre", "prouve", "pourquoi", "analyse en profondeur", "compare", "optimise", "raisonne"],
    "classification": ["classe", "catégorise", "classifie", "classify", "sentiment"]
}

def analyze_prompt(prompt: str, requested_task: str) -> dict:
    lower = prompt.lower()
    task = requested_task
    if task == "auto":
        task = "general"
        for candidate, words in TASK_KEYWORDS.items():
            if any(w in lower for w in words):
                task = candidate
                break

    word_count = len(re.findall(r"\w+", prompt, flags=re.UNICODE))
    complexity_score = 0
    if word_count > 100: complexity_score += 1
    if word_count > 500: complexity_score += 1
    if any(w in lower for w in ["détaillé", "detailled", "étape par étape", "step by step", "complet", "complexe"]):
        complexity_score += 1
    if task in ("coding", "reasoning"): complexity_score += 1

    complexity = "low" if complexity_score <= 1 else ("medium" if complexity_score == 2 else "high")
    return {
        "task_type": task,
        "complexity": complexity,
        "prompt_word_count": word_count,
        "analysis_method": "heuristic_rules",
        "note": "Analyse heuristique du MVP ; elle n'est pas issue d'un classifieur entraîné."
    }

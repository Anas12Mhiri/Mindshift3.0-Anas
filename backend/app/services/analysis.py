"""Analyse du prompt : type de tâche, complexité (0-100), longueur de réponse attendue, barre de qualité.

Heuristique transparente (français + anglais), identique à celle du frontend.
Ce n'est pas un classifieur entraîné : chaque décision est expliquée par des « signaux ».
"""
import re

from app.config import settings
from app.services import catalog

TASK_KEYWORDS = {
    "coding": ["code", "python", "javascript", "bug", "debug", "fonction", "function", "algorithm", "algorithme", "sql", "api", "```"],
    "summarization": ["résume", "resume", "résumé", "summarize", "summary", "synthèse", "summarise", "tl;dr"],
    "translation": ["traduis", "traduire", "translation", "translate", "en anglais", "en français", "in english", "in french"],
    "reasoning": ["démontre", "prouve", "prove", "proof", "pourquoi", "why", "théorème", "theorem", "raisonne", "derive"],
    "classification": ["classe", "catégorise", "classifie", "classify", "sentiment"],
}
# Base de complexité par type de tâche et benchmark de qualité associé
TASKS = {
    "general": (15, "ifb"), "coding": (35, "code"), "summarization": (10, "ifb"),
    "translation": (8, "ifb"), "reasoning": (40, "sci"), "classification": (10, "ifb"),
}
KW_REASON = ["why", "pourquoi", "explain", "explique", "prove", "prouve", "démontre", "derive", "analy", "compare", "optimi",
             "debug", "step by step", "étape par étape", "trade-off", "architecture", "design", "strategy", "stratégie",
             "algorithm", "algorithme", "edge case", "complexity", "complexité", "too slow", "performance", "evaluate", "évalue"]
KW_SIMPLE = ["typo", "faute", "corrige", "translate", "traduis", "rephrase", "reformule", "rewrite", "summarize", "résume",
             "summary", "bullet", "liste", "list ", "define", "définis", "correct", "spell", "shorten", "raccourcis"]
RE_CODE = re.compile(r"```|\bdef\s|\bfunction\b|\bclass\s|=>|\breturn\b|\bSELECT\b|\bimport\s", re.I | re.M)
RE_MATH = re.compile(r"\b(theorem|théorème|integral|intégrale|derivative|dérivée|equation|équation|matrix|matrice|probabilit|"
                     r"square root|racine carrée|irrational|irrationnel|prime|premier|lemma|lemme)\b|[∫∑√π]|\d+\s*[\^*/=]\s*\d+", re.I)
RE_SHORT = re.compile(r"\b(bullet|brief|short|bref|courte?|une phrase|one sentence|tl;?dr|en \d+ (mots|phrases|points)|in \d+ (words|sentences|bullets?|points?))\b", re.I)
RE_LONG = re.compile(r"\b(detailed|détaillée?|in depth|en profondeur|essay|essai|article|report|rapport|comprehensive|complet|step by step|étape par étape)\b", re.I)


def detect_task(lower: str) -> str:
    for task, words in TASK_KEYWORDS.items():
        if any(w in lower for w in words):
            return task
    return "general"


def analyze_prompt(prompt: str, requested_task: str = "auto", reply_length: str = "auto") -> dict:
    text = prompt.strip()
    lower = text.lower()
    task = detect_task(lower) if requested_task == "auto" else requested_task
    base, metric = TASKS.get(task, TASKS["general"])
    words = len(re.findall(r"\w+", text, flags=re.UNICODE))
    signals = [f"{task} task (base {base})"]
    score = base + min(20, words / 15)
    if words > 60:
        signals.append(f"long input ({words} words)")
    if RE_CODE.search(text):
        score += 15; signals.append("contains code")
    if RE_MATH.search(text):
        score += 12; signals.append("maths / formal reasoning")
    reason_hits = [k for k in KW_REASON if k in lower]
    score += min(24, 8 * len(reason_hits))
    if reason_hits:
        signals.append("reasoning cues: " + ", ".join(reason_hits[:3]))
    if text.count("?") > 1:
        score += 5; signals.append("several questions")
    simple_hits = [k for k in KW_SIMPLE if k in lower]
    score -= min(20, 10 * len(simple_hits))
    if simple_hits:
        signals.append("simple-task cues: " + ", ".join(simple_hits[:3]))
    score = int(max(0, min(100, round(score))))
    complexity = "low" if score < 35 else ("medium" if score < 62 else "high")

    # Longueur de réponse attendue → catégorie du dataset
    if reply_length != "auto":
        expected = int(reply_length)
    elif RE_SHORT.search(text):
        expected = 300
    elif RE_LONG.search(text):
        expected = 1500
    elif task in ("summarization", "translation", "classification") and words < 400:
        expected = 300
    elif task == "general" and complexity == "low":
        expected = 300
    elif complexity == "high":
        expected = 1500
    else:
        expected = 1000
    expected = catalog.nearest_length(expected)

    # Barre de qualité : % du meilleur score disponible sur le benchmark de la tâche
    pct = settings.quality_threshold_pct if complexity == "high" else (max(0.0, settings.quality_threshold_pct - 20) if complexity == "medium" else 0.0)
    best = catalog.best_score(metric, expected)
    required = round(pct / 100 * best, 1)

    return {
        "task_type": task, "complexity": complexity, "complexity_score": score, "signals": signals,
        "prompt_word_count": words, "expected_tokens": expected, "quality_metric": catalog.METRICS[metric],
        "metric_key": metric, "required_score": required, "required_pct": pct, "best_available_score": best,
        "analysis_method": "heuristic_rules",
        "note": "Heuristic analysis (not a trained classifier); every decision is explained by its signals.",
    }

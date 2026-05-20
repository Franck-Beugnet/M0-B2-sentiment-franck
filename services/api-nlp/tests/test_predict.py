"""Tests pour POST /predict — endpoint de classification de sentiment.

Appelle l'API locale réelle sur http://localhost:8000 (pas de mock).
L'API doit être démarrée avant de lancer la suite.

Couverture :
    1. Cas valide     → HTTP 200 + structure SentimentOut conforme
    2. Texte invalide → HTTP 422 (vide, espaces seuls, > 2000 car.)
    3. Paramétré CSV  → 3 reviews réelles, sentiment retourné == sentiment_attendu
"""
from __future__ import annotations

import csv
from pathlib import Path

import httpx
import pytest

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

_BASE_URL = "http://localhost:8000"
_PREDICT_URL = f"{_BASE_URL}/predict"
_CSV_PATH = Path(__file__).parents[3] / "data" / "sample_reviews.csv"


def _csv_sample(n: int = 3) -> list[tuple[str, str]]:
    """Retourne les *n* premières lignes ``(texte, sentiment_attendu)`` du CSV."""
    rows: list[tuple[str, str]] = []
    with _CSV_PATH.open(encoding="utf-8", newline="") as fh:
        for row in csv.DictReader(fh):
            rows.append((row["texte"], row["sentiment_attendu"]))
            if len(rows) == n:
                break
    return rows


# ---------------------------------------------------------------------------
# Test 1 — Cas valide : HTTP 200 + structure de réponse conforme
# ---------------------------------------------------------------------------

def test_predict_valid_returns_200_and_structure() -> None:
    """POST /predict avec un texte valide renvoie 200 et un corps JSON conforme à SentimentOut."""
    resp = httpx.post(_PREDICT_URL, json={"texte": "Personnel charmant, chambre impeccable !"})

    assert resp.status_code == 200

    body = resp.json()
    # Présence des champs obligatoires
    assert {"sentiment", "scores_5_stars", "model_name"} <= set(body.keys())
    # Valeur de sentiment dans l'énumération métier
    assert body["sentiment"] in {"négatif", "neutre", "positif"}
    # scores_5_stars : exactement les cinq labels étoile
    assert set(body["scores_5_stars"]) == {"1 star", "2 stars", "3 stars", "4 stars", "5 stars"}
    # Toutes les valeurs sont bien des flottants
    assert all(isinstance(v, float) for v in body["scores_5_stars"].values())
    # model_name non vide
    assert body["model_name"]


# ---------------------------------------------------------------------------
# Test 2 — Validation : texte vide / trop long → 422
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "texte,label",
    [
        ("", "vide (longueur 0)"),
        ("   ", "uniquement des espaces"),
        ("a" * 2001, "longueur > 2000 caractères"),
    ],
)
def test_predict_invalid_text_returns_422(texte: str, label: str) -> None:
    """POST /predict avec texte invalide renvoie 422 Unprocessable Entity."""
    resp = httpx.post(_PREDICT_URL, json={"texte": texte})
    assert resp.status_code == 422, f"Attendu 422 pour le cas : {label}"


# ---------------------------------------------------------------------------
# Test 3 — Paramétré sur 3 reviews du CSV (vrai modèle, pas de mock)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("texte,sentiment_attendu", _csv_sample(31))
def test_predict_csv_reviews_match_expected_sentiment(
    texte: str, sentiment_attendu: str
) -> None:
    """POST /predict sur une review CSV : le vrai modèle doit retourner sentiment_attendu."""
    resp = httpx.post(_PREDICT_URL, json={"texte": texte}, timeout=30.0)

    assert resp.status_code == 200
    assert resp.json()["sentiment"] == sentiment_attendu, (
        f"Attendu «{sentiment_attendu}», obtenu «{resp.json()['sentiment']}»\n"
        f"Texte : {texte[:100]}…"
    )

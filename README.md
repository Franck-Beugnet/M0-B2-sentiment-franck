# M0-B2 — Analyse de sentiment FR · Aubergine Hôtels

Classification automatique des avis clients en 3 classes métier (**négatif / neutre / positif**)
via le modèle [`cmarkea/distilcamembert-base-sentiment`](https://huggingface.co/cmarkea/distilcamembert-base-sentiment) (5 étoiles → mapping métier).

---

## Architecture

```mermaid
graph TD
    subgraph Client
        U([👤 Utilisateur])
    end

    subgraph Docker réseau m0b2-net
        UI["🖥️ UI Streamlit\nport 8501\n(ui-streamlit)"]
        API["⚡ API FastAPI\nport 8000\n(api-nlp)"]
        subgraph Inférence
            PIPE["🤗 pipeline\ntext-classification"]
            MODEL["DistilCamemBERT\ncmarkea/distilcamembert-base-sentiment\n5 classes étoiles"]
            MAP["Mapping métier\n1-2★ → négatif\n3★  → neutre\n4-5★ → positif"]
        end
    end

    subgraph Volumes
        CACHE[("📦 ./models/\ncache HF")]
        LOGS[("📄 ./logs/\nlogs rotatifs")]
    end

    U -->|"saisit une review"| UI
    UI -->|"POST /predict\n{ texte }"| API
    API --> PIPE
    PIPE --> MODEL
    MODEL -->|"scores 5★"| MAP
    MAP -->|"SentimentOut\n(sentiment + scores_5_stars)"| API
    API -->|"JSON réponse"| UI
    UI -->|"affiche sentiment\net bar chart 5★"| U

    MODEL -.->|"chargé au démarrage\n(lifespan)"| CACHE
    API -.->|"rotation 5 MB / 7 j"| LOGS
```

### Flux de données

| Étape | Détail |
|-------|--------|
| `POST /predict` | Payload `{ "texte": "..." }` → validé par Pydantic (`ReviewIn`) |
| Pipeline HF | `pipeline("text-classification", top_k=None)` → 5 probabilités (une par étoile) |
| Mapping | Label argmax converti en 3 classes via `map_stars_to_sentiment()` |
| Réponse | `{ sentiment, scores_5_stars, model_name, latency_ms }` |

---

## Lancement rapide

```bash
# 1. Copier l'env
cp .env.example .env          # ou créer un .env minimal (voir ci-dessous)

# 2. Démarrer la stack
docker compose up --build

# 3. Accès
# UI  → http://localhost:8501
# API → http://localhost:8000/docs
```

`.env` minimal :

```env
MODEL_NAME_HF=cmarkea/distilcamembert-base-sentiment
MAX_TEXT_LENGTH=2000
```

---

## Endpoints API

| Méthode | Route | Description |
|---------|-------|-------------|
| `GET` | `/health` | Statut service + `model_loaded` |
| `GET` | `/info` | Métadonnées modèle (classes, max length) |
| `POST` | `/predict` | Inférence sur une review FR |

---

## Justification du seuil de mapping retenu (5★ → 3 classes)

### Mapping appliqué

| Score modèle | Label étoile | Classe métier |
|:---:|---|---|
| Argmax = 1★ ou 2★ | Insatisfaction marquée | **négatif** |
| Argmax = 3★ | Ambivalence / attentes satisfaites sans enthousiasme | **neutre** |
| Argmax = 4★ ou 5★ | Satisfaction ou enthousiasme | **positif** |

### Raisonnement

Le modèle [`cmarkea/distilcamembert-base-sentiment`](https://huggingface.co/cmarkea/distilcamembert-base-sentiment)
produit 5 probabilités correspondant aux notes Allociné/Amazon (1 à 5 étoiles).
Le choix de regrouper ces 5 classes en 3 résulte d'un **arbitrage métier**, pas d'une contrainte technique.

**Pourquoi 1★ et 2★ → négatif ?**
Une note de 1 ou 2 étoiles correspond à une insatisfaction clairement exprimée : problèmes de confort,
personnel défaillant, conditions sanitaires inacceptables. Dans le contexte hôtelier,
tout avis dans cette fourchette doit déclencher une alerte opérationnelle. Fusionner ces deux classes
évite une fausse granularité : la distinction 1★/2★ n'est pas actionnellement utile pour les équipes.

**Pourquoi 3★ seul → neutre ?**
La note 3 étoiles est le signal le plus ambigu : elle traduit une expérience conforme aux attentes,
sans déception majeure ni enthousiasme. C'est le seuil naturel de l'échelle de Likert à 5 points.
Fusionner 3★ avec le négatif sur-alerterait les équipes sur des séjours acceptables ;
le fusionner avec le positif gonflerait artificiellement le taux de satisfaction.

**Pourquoi 4★ et 5★ → positif ?**
Une note de 4 ou 5 étoiles exprime une satisfaction avérée. La distinction entre les deux est
souvent affaire de style rédactionnel (le client 4★ tempère, le client 5★ s'enthousiasme) plutôt
que d'une différence de satisfaction réelle. Les regrouper en une seule classe positive simplifie
les tableaux de bord sans perte d'information utile.

**Asymétrie du coût d'erreur**
Dans un contexte hôtelier, un **faux positif** (avis négatif classé positif) est plus coûteux
qu'un **faux négatif** (avis positif classé négatif) : il fait manquer un signal d'alerte.
Ce mapping conservateur — où le négatif est capté dès 2★ — est donc aligné sur la politique
qualité. À terme, si le métier souhaite prioriser la précision sur le rappel,
on pourrait envisager de ramener le seuil négatif à 1★ uniquement et de créer une classe
intermédiaire "mitigé" pour 2★.

> **Source** : recommandation officielle Hugging Face pour ce modèle
> ([voir la fiche modèle](https://huggingface.co/cmarkea/distilcamembert-base-sentiment#tf-allocin%C3%A9-and-barthez-sentiment-classification)).
> Ce seuil est à challenger périodiquement avec les équipes métier sur la base des données réelles.

---

## Problématique d'évaluation — 6 cas KO sur `sample_reviews.csv`

Le modèle produit une prédiction basée **uniquement sur le signal lexical** du texte,
sans comprendre l'ironie, le sous-entendu ni la double négation.
La note client (`note_client`) et le `sentiment_attendu` du CSV représentent la **vérité terrain** ;
la prédiction modèle peut en diverger.

À noter également que l'échelle d'appréciation est subjective et varie d'un utilisateur à l'autre : certains attribuent spontanément 4 ou 5 étoiles malgré des défauts explicitement relevés dans leur texte, tandis que d'autres se montrent très exigeants pour une expérience globalement positive. La note client n'est donc pas toujours un reflet fidèle du sentiment exprimé dans le texte, ce qui complique la construction d'une vérité terrain fiable.

Sur les 30 avis du fichier [`data/sample_reviews.csv`](data/sample_reviews.csv),
**6 cas sont en échec** (prédiction ≠ sentiment attendu) :

| id | Hôtel | Extrait de la review | Attendu | Prédit | Cause |
|----|-------|----------------------|---------|--------|-------|
| 4 | Aubergine La Rochelle | *"Chambre superbe avec vue sur le port mais petit-déjeuner décevant et service très lent."* | neutre | **positif** | Termes trompeur : les termes positifs forts (*superbe*, *vue*) dominent lexicalement et font monter le score 4-5★ |
| 5 | Aubergine Biarritz | *"Personnel charmant, comme une porte de prison. Trois quarts d'heure d'attente au check-in."* | négatif | **positif** | Ironie : *"Personnel charmant"* est lu littéralement par le modèle |
| 8 | Aubergine Pau | *"Mieux que la dernière fois, c'est déjà ça. Reste que la douche fuit toujours dans la salle de bain."* | négatif | **neutre** | Termes trompeur : la comparaison relative (*mieux que*) adoucit le signal négatif |
| 12 | Aubergine Arcachon | *"On a passé un séjour qu'on n'oubliera pas. La climatisation en panne en plein août, sympa."* | négatif | **positif** | Ironie : *"qu'on n'oubliera pas"* et *"sympa"* sont des termes positifs pris au premier degré |
| 17 | Aubergine Agen | *"L'hôtel n'est plus ce qu'il était, je m'en souviens autrement quand j'y allais étudiant."* | négatif | **neutre** | Nostalgique : aucun mot négatif fort, le regret est exprimé par contraste nostalgique |
| 26 | Aubergine Saintes | *"Si vous aimez attendre 25 minutes pour un check-in, c'est l'endroit rêvé. Sinon, passez votre chemin."* | négatif | **positif** | Ironie conditionnelle : *"l'endroit rêvé"* est une expression très positive que le modèle capte sans la condition sarcastique |

### Analyse des causes racines

Causes des 6 cas KO
- "Ironie / sarcasme" : 3
- "Termes lexical trompeur" : 1
- "Nostalgique" : 1

### Ce que ça implique pour le métier

- **Faux positifs** (négatif prédit positif — ids 5, 12, 26) : risque le plus coûteux pour Aubergine Hôtels.
  Un avis négatif ironique classé positif n'alerte pas les équipes opérationnelles.
- **Faux neutre** (négatif prédit neutre — ids 8, 17) : moins grave mais le problème client reste silencieux.
- **Faux positif sur neutre** (id 4) : impact modéré, mais fausse les KPIs de satisfaction.

> **Piste d'amélioration** : affiner le mapping métier (ex. séparer 3★ → neutre uniquement si aucune
> polarité forte détectée) ou fine-tuner le modèle sur des données annotées avec les cas ironiques.


### Variante avancée — arbitrage par somme de probabilités voisines

Lorsque l'argmax tombe sur un **label frontière** (2★ entre négatif et neutre, 4★ entre neutre et
positif), l'utiliser seul ignore la masse de probabilité de la classe adjacente.
Une alternative consiste à **sommer les probabilités des labels voisins** pour trancher :

| Argmax | Comparaison | Décision |
|--------|-------------|----------|
| **2★** | P(1★) + P(2★) vs P(2★) + P(3★) | négatif si la 1re somme est plus grande, neutre sinon |
| **4★** | P(4★) + P(5★) vs P(3★) + P(4★) | positif si la 1re somme est plus grande, neutre sinon |

> **Note** : P(2★) et P(4★) se simplifient dans la comparaison (terme commun des deux sommes).
> La règle se réduit donc à :
> - argmax = 2★ → comparer **P(1★) vs P(3★)**
> - argmax = 4★ → comparer **P(5★) vs P(3★)**

Cette approche réduit mécaniquement les faux positifs sur les avis mitigés (ex. id=4, id=8)
en tenant compte de l'incertitude du modèle aux frontières de classe, sans modifier l'entraînement.

#### Résultat sur a variante

L'exécution des tests sur cette variante révèle plus d'erreur 8 vs 6. Les cas problématiques sont toujours remonté. 

=> Conclusion **Hypohtèse variante 2 KO**


---

## Pourquoi ne pas avoir utilisé GPT-4 (ou un LLM équivalent) ?

### 1. Latence

Sur CPU standard (hors GPU dédié), `distilcamembert-base-sentiment` répond en **~150–400 ms**
par review. GPT-4 via l'API OpenAI tourne entre **1 et 5 secondes** en conditions normales,
et peut grimper à 10–15 s en heure de pointe. Pour un traitement en masse de milliers d'avis
(pipeline nocturne, import CSV), ce ratio de ×10 à ×30 n'est pas acceptable.

### 2. Taille et maîtrise du modèle

DistilCamemBERT pèse **~250 Mo** sur disque (visible dans `models/hub/`), tourne entièrement
**en local dans le conteneur Docker**, sans dépendance réseau après le premier téléchargement.
Un LLM as-a-service crée une dépendance externe : coupure API, changement de modèle côté
fournisseur, ou simple dépassement de quota peuvent bloquer la production sans préavis.

### 3. Transparence des scores 5★ — explicabilité métier

Le modèle retourne **5 probabilités brutes** (une par étoile), visibles dans le champ
`scores_5_stars` de chaque réponse et affichées en bar chart dans l'UI. Cela permet :

- de **tracer la confiance** du modèle (un score 3★ à 0,95 vs. un score étalé sur 3★/4★ n'ont
  pas la même valeur opérationnelle) ;
- de **justifier auprès du métier** pourquoi un avis est classé neutre plutôt que positif ;
- d'appliquer la variante v2 (somme de probabilités voisines) sans re-entraînement.

Avec GPT-4 en mode classification par prompt, on obtient un label texte (`"positif"`) sans
distribution de probabilité fiable — ce qui rend l'explicabilité et l'audit quasi impossibles.

### 4. Coût d'inférence

| Critère | DistilCamemBERT (local) | GPT-4o (API) |
|---------|------------------------|-------------|
| Coût par requête | ~0 € (CPU mutualisé) | ~0,002–0,01 € / appel |
| 10 000 avis/mois | négligeable | **20–100 €/mois** |
| 1 M avis/an | coût infra fixe | **2 000–10 000 €/an** |
| Données envoyées à un tiers | aucune | oui — RGPD à gérer |

### 5. Confidentialité

Les avis clients contiennent des données potentiellement nominatives. Les envoyer à une API tierce impose un audit
sécurité, RGPD et un risque de fuite. Le modèle local élimine ce vecteur de risque.

### Conclusion

GPT-4 serait pertinent si la tâche était **ouverte et générative** (rédiger une réponse à
l'avis, résumer 500 reviews en une synthèse, détecter des thèmes émergents). Pour une
classification répétitive sur un domaine fermé (3 classes, textes FR courts), un modèle
spécialisé et hébergé localement est systématiquement préférable : plus rapide, moins coûteux,
explicable, et maîtrisé de bout en bout.

---

## Structure du projet

```
.
├── data/
│   └── sample_reviews.csv       # 30 avis annotés (vérité terrain)
├── models/
│   └── hub/                     # cache HF monté en volume Docker
├── services/
│   ├── api-nlp/                 # FastAPI + transformers
│   │   ├── app/
│   │   │   ├── main.py          # routes + lifespan
│   │   │   ├── inference.py     # predict_sentiment + map_stars_to_sentiment
│   │   │   └── schemas.py       # Pydantic ReviewIn / SentimentOut
│   │   └── tests/               # pytest (health + predict)
│   └── ui-streamlit/
│       └── app.py               # interface utilisateur
├── postman/
│   └── M0-B2_collection.json    # collection Postman prête à l'emploi
└── docker-compose.yml
```

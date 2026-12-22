# 🎓 INSA Assistant

Un assistant intelligent basé sur RAG (Retrieval-Augmented Generation) pour les étudiants de l'INSA Centre Val de Loire. Ce système permet de poser des questions sur les cours et d'obtenir des réponses précises basées sur les documents pédagogiques.

![INSA Logo](assets/insa_logo.png)

## ✨ Fonctionnalités

- 🔍 **Scraping automatique** : Télécharge les documents depuis Celene
- 📄 **Conversion intelligente** : Transforme PDF, DOCX et autres formats en JSON
- 🧠 **Embeddings vectoriels** : Indexation sémantique avec Qdrant
- 💬 **Chat interactif** : Interface web moderne avec Streamlit
- 🤖 **Génération de réponses** : Utilise Ollama (Mistral, Phi, Llama2, etc.)
- 📚 **Sources citées** : Affiche les documents utilisés pour chaque réponse
- 🎨 **Interface sombre** : Design moderne et confortable

## 🏗️ Architecture

```
Documents Celene
    ↓
Scraper (celene_scraper.py)
    ↓
Documents locaux (Data/)
    ↓
Conversion (Convert/)
    ↓
JSON structuré (Data_json/)
    ↓
Embeddings (embed_to_qdrant.py)
    ↓
Qdrant Vector DB
    ↓
RAG System (rag_system.py)
    ↓
Web Interface (web_app.py)
```

## 📋 Prérequis

- Python 3.10+
- Docker (pour Qdrant)
- Ollama (pour les LLM)
- Compte Celene INSA

## 🚀 Installation rapide

### 1. Cloner le projet

```bash
git clone <repository-url>
cd INSAssistant
```

### 2. Installer les dépendances Python

```bash
# Tout installer
pip install -r requirements.txt

# Ou seulement une partie
pip install -r requirements_scraper.txt            # Scraping
pip install -r Convert/requirements_embedding.txt  # Conversion et indexation
pip install -r requirements_web.txt                # Interface web et CLI
```

### 3. Lancer Qdrant (base vectorielle)

```bash
docker run -d -p 6333:6333 \
    -v $(pwd)/qdrant_storage:/qdrant/storage:z \
    --name qdrant \
    qdrant/qdrant
```

Vérifier que Qdrant fonctionne :
```bash
curl http://localhost:6333/healthz
```

### 4. Installer Ollama et télécharger un modèle

```bash
# Installer Ollama
curl -fsSL https://ollama.com/install.sh | sh

# Télécharger un modèle (au choix)
ollama pull phi          # Rapide et léger (recommandé)
ollama pull mistral      # Équilibré qualité/vitesse
ollama pull llama2       # Haute qualité mais plus lent
```

## 📖 Utilisation

### Étape 1 : Scraper les documents depuis Celene

1. Configurer vos identifiants :

```bash
cp celene.conf.sample celene.conf
# Éditer celene.conf avec vos identifiants
```

2. Lancer le scraper :

```bash
python3 celene_scraper.py
```

Les documents seront téléchargés dans `Data/` (`root_dir` dans `celene.conf`). Les fichiers déjà
présents ne sont pas retéléchargés.

```bash
python3 celene_scraper.py list                 # Lister les cours et leurs ID
python3 celene_scraper.py scrape-course 12345  # Un seul cours
python3 celene_scraper.py --no-cache           # Tout retélécharger (documents mis à jour)
python3 celene_scraper.py --open-links         # Ouvrir aussi les ressources URL dans le navigateur
```

### Étape 2 : Convertir les documents en JSON

```bash
python3 Convert/Convert_all_to_json.py

# Réparer les accents cassés par l'extraction PDF (recommandé)
python3 Convert/clean_json_text.py
```

Les fichiers JSON seront dans `Data_json/` (`cours.pdf` → `cours.pdf.json`)

### Étape 3 : Créer les embeddings et indexer dans Qdrant

```bash
python3 Convert/embed_to_qdrant.py
```

Relancer la commande met à jour les documents sans créer de doublons.

Options utiles :
```bash
# Test avec 10 fichiers seulement
python3 Convert/embed_to_qdrant.py --limit 10

# Changer la taille des chunks
python3 Convert/embed_to_qdrant.py --chunk-size 1000

# Repartir d'une collection vide (obligatoire après un changement de modèle)
python3 Convert/embed_to_qdrant.py --recreate
```

> ⚠️ L'indexation et la recherche doivent utiliser le même modèle d'embedding. Pour en changer,
> modifier `EMBEDDING_MODEL` dans `insa_assistant/config.py`, puis réindexer avec `--recreate`.

### Étape 4 : Lancer l'interface web

```bash
streamlit run web_app.py
```

L'application sera accessible sur : **http://localhost:8501**

Ou en ligne de commande :

```bash
python3 rag_system.py                                         # Mode interactif
python3 rag_system.py -q "Comment installer Apache2 ?"        # Une question
python3 rag_system.py -q "Comment installer Apache2 ?" --context-only  # Recherche seule, sans LLM
```

## 💡 Utilisation de l'interface web

### Poser des questions

Exemples de questions :
- "Qu'est-ce que la cryptographie ?"
- "Comment fonctionne le protocole TCP/IP ?"
- "Explique-moi les chaînes de Markov"
- "Comment installer Apache2 ?"

### Configuration (Sidebar)

- **Modèle LLM** : Choisir entre phi (rapide), mistral (équilibré), llama2 (qualité)
- **Nombre de documents** : 1-10 documents à récupérer (moins = plus rapide)
- **Pertinence minimale** : Ignorer les documents trop éloignés de la question (0,35 par défaut)
- **Afficher les sources** : Voir les documents utilisés pour la réponse
- **Connexion Qdrant** : Modifier host/port si nécessaire

### Raccourcis

- **🔄 Réinitialiser** : Efface le cache et redémarre
- **🗑️ Effacer l'historique** : Nettoie la conversation
- **💡 Exemples de questions** : Questions pré-remplies

## 📁 Structure du projet

```
INSAssistant/
├── celene_scraper.py           # CLI : téléchargement depuis Celene
├── rag_system.py               # CLI : questions/réponses
├── web_app.py                  # Interface web Streamlit
├── evaluate.py                 # CLI : évaluation de la recherche
├── evaluation/                 # Questions annotées
├── celene.conf.sample          # Exemple de configuration (à copier en celene.conf)
├── requirements*.txt           # Dépendances
├── insa_assistant/             # Modules partagés par tous les scripts
│   ├── config.py               # Valeurs par défaut (modèles, Qdrant, dossiers, chunks)
│   ├── converter.py            # Extraction PDF, Word, code, texte → JSON
│   ├── json_store.py           # Lecture, écriture et validation des JSON
│   ├── text_cleaning.py        # Normalisation et réparation du texte
│   ├── text_quality.py         # Détection des problèmes de texte
│   ├── chunking.py             # Découpage en chunks
│   ├── vector_store.py         # Embeddings + Qdrant (indexation et recherche)
│   ├── assistant.py            # Pipeline RAG + Ollama (réponse en streaming)
│   ├── evaluation.py           # Métriques de recherche et seuil conseillé
│   └── console.py              # Affichage UTF-8 sous Windows
├── Celene_parser/              # Authentification CAS, parsing et téléchargement Celene
├── Convert/                    # CLI de préparation des données
│   ├── Convert_all_to_json.py  # Documents → JSON
│   ├── clean_json_text.py      # Réparation des accents
│   ├── check_cleaned_text.py   # Contrôle qualité du texte
│   ├── remove_corrupted_json.py
│   ├── embed_to_qdrant.py      # Indexation dans Qdrant
│   └── README_EMBEDDING.md
├── tests/                      # Tests (pytest)
├── Data/                       # Documents bruts (PDF, DOCX, etc.)
├── Data_json/                  # Documents convertis en JSON
├── qdrant_storage/             # Base de données Qdrant
└── Logs/                       # Logs du scraper
```

## ⚙️ Configuration avancée

### Performance

Pour améliorer la vitesse de réponse :

1. **Utiliser un modèle plus léger** : `phi` plutôt que `mistral`
2. **Réduire le nombre de documents** : 3 au lieu de 5
3. **Chunks plus petits** : `--chunk-size 512` (par défaut)
4. **GPU** : Configurer Ollama pour utiliser le GPU si disponible

### Modèles d'embedding disponibles

| Modèle | Dimensions | Langues | Vitesse |
|--------|-----------|---------|---------|
| `paraphrase-multilingual-mpnet-base-v2` (défaut) | 768 | Multi | Moyen |
| `dangvantuan/sentence-camembert-large` | 1024 | FR | Lent |
| `all-MiniLM-L6-v2` | 384 | EN | Rapide |

### Modèles LLM supportés

| Modèle | Taille | Vitesse | Qualité | Usage |
|--------|--------|---------|---------|-------|
| **phi** | 1.6 GB | ⚡⚡⚡ | ⭐⭐ | Rapide pour usage général |
| **mistral** | 4.4 GB | ⚡⚡ | ⭐⭐⭐ | Équilibré (recommandé) |
| **llama2** | 7 GB | ⚡ | ⭐⭐⭐⭐ | Haute qualité |
| **codellama** | 7 GB | ⚡ | ⭐⭐⭐⭐ | Questions code/programmation |
| **deepseek-coder** | 6.7 GB | ⚡⚡ | ⭐⭐⭐⭐ | Spécialisé programmation |

## 📏 Évaluer la recherche

`evaluate.py` vérifie que les bons documents sont trouvés, sans appeler le LLM. À lancer avant et
après chaque changement de modèle d'embedding, de taille de chunks ou de seuil.

```bash
cp evaluation/questions.sample.json evaluation/questions.json
# Remplacer les questions et les documents attendus par ceux de vos cours
python3 evaluate.py
```

Chaque question indique les documents attendus (`"TD1.pdf"`, ou `"Reseaux/TD1.pdf"` si le nom est
ambigu). Une liste vide désigne une question hors sujet, qui ne doit trouver aucun document.
Visez 20 à 30 questions de cours et une dizaine de questions hors sujet.

| Mesure | Signification |
|--------|---------------|
| trouvé | Part des questions de cours dont un document attendu est récupéré |
| MRR | Idem, pondéré par le rang (100 % : toujours en premier) |
| hors sujet rejeté | Part des questions hors sujet laissées sans document |

Le script affiche aussi le seuil conseillé pour vos documents : le reporter dans `MIN_SCORE`
(`insa_assistant/config.py`), ou l'essayer avec `--min-score`.

## 🧪 Tests

```bash
pip install pytest
pytest
```

Les tests n'ont besoin ni de Qdrant, ni d'Ollama, ni d'un accès à Celene.

## 🔧 Dépannage

### "Collection holds …-d vectors but …"

La collection a été indexée avec un autre modèle d'embedding : relancer
`python3 Convert/embed_to_qdrant.py --recreate`.

### Qdrant ne démarre pas

```bash
docker ps                # Vérifier le conteneur
docker logs qdrant       # Voir les erreurs
docker restart qdrant    # Redémarrer
```

### Ollama ne répond pas

```bash
ollama list              # Vérifier les modèles installés
ollama pull phi          # Télécharger un modèle
ollama serve             # Démarrer le service (si nécessaire)
```

## 🌐 Déploiement en production

### Sur un serveur

```bash
# Lancer sur toutes les interfaces réseau
streamlit run web_app.py --server.address 0.0.0.0 --server.port 8501
```

Accès depuis un autre PC : `http://<server-ip>:8501`

### Avec authentification

Modifier `.streamlit/config.toml` :

```toml
[server]
enableCORS = false
enableXsrfProtection = true

[browser]
gatherUsageStats = false
```

## 📊 Statistiques et monitoring

### Vérifier l'état de Qdrant

```bash
# Via API
curl http://localhost:6333/collections | jq

# Dashboard web
firefox http://localhost:6333/dashboard
```

### Logs de l'application

- Les logs du scraper sont dans `Logs/`
- Les logs de Streamlit s'affichent dans le terminal
- Les logs Ollama : `journalctl -u ollama` (si installé en service)

## 📄 Licence

Ce projet est développé pour un usage éducatif à l'INSA Centre Val de Loire.

## 📞 Contact & Support

Pour tout problème ou question :
- Créer une issue sur GitHub
- Consulter les README spécifiques :
  - [README_EMBEDDING.md](Convert/README_EMBEDDING.md) - Guide des embeddings

---

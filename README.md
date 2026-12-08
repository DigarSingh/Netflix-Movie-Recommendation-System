# Netflix Movie Recommendation System

A content- and quality-aware movie recommendation system built on the TMDB 5000 dataset using Python, scikit-learn, and Streamlit.

![Netflix Movie Recommendation](https://img.shields.io/badge/Netflix-Movie%20Recommender-red)
![Python](https://img.shields.io/badge/Python-3.10+-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-1.36+-blue)
![Machine Learning](https://img.shields.io/badge/ML-TF--IDF%20%2B%20Hybrid%20Ranking-green)

## Overview

This application recommends movies by combining weighted metadata similarity (genres, directors, top cast, and keywords), cleaned/stemmed narrative TF-IDF similarity (title, tagline, overview), and an adjustable IMDb-style weighted quality blend.

## Features

- **Centered Natural Search & Disambiguation:** Real text search input over all **4,803 unique TMDB titles** with typo tolerance (e.g., `incepton` -> `Inception`) and inline disambiguation chips for colliding titles (e.g., `Batman (1989)` vs `Batman (1966)`).
- **Interactive Discovery:** One-click quick picks, **Surprise me** random recommendation, **Discover Movies** browse view (`Popular`, `Top Rated`, `Newest`), and **"More like this"** pivoting on every card.
- **Explainable Recommendations:** Every pick shows relative fit %, TMDB/IMDb ratings, and why it matched (shared director, cast, genres, or themes).
- **Filtering & Tuning:** Filter by genre, release year range, minimum TMDB rating, number of picks (`5` / `10` / `15`), and a **Quality boost** slider.
- **Watchlist & External Links:** Save favorites to a session watchlist with one-click CSV export, plus direct links to TMDB, IMDb, and trailers.
- **Fast & Lightweight Artifacts:** Precomputed top-150 neighbor table (`artifacts/similarity_topk.npz`, ~2.05 MB) and compressed metadata catalog (`artifacts/movies_catalog.json.gz`, ~1.46 MB) replace the legacy 185 MB dense `similarity.pkl` matrix (~98% smaller, no Git LFS required).

## Technologies Used

- **Python 3.10+**
- **scikit-learn & NLTK:** Weighted TF-IDF vectorization, Porter stemming, and cosine similarity (with optional offline `sentence-transformers` embedding blend)
- **Pandas & NumPy:** Dataset deduplication (`id == movie_id`), weighted rating calculation, and `uint16`/`float16` top-K storage
- **Streamlit:** Interactive web UI and caching (`@st.cache_resource` / `@st.cache_data`)

## Project Structure

```text
.
├── app.py                              # Streamlit web interface
├── recommender.py                      # Core search, filter, and recommendation engine
├── posters.py                          # Concurrent OMDb/TMDB/IMDb poster & trailer client
├── build_model.py                      # Reproducible CLI pipeline to build compact artifacts
├── styles.css                          # Dark cinema Streamlit styling
├── artifacts/
│   ├── movies_catalog.json.gz          # Enriched 4,803-movie catalog (~1.46 MB)
│   └── similarity_topk.npz             # Top-150 neighbor indices & scores (~2.05 MB)
├── Netflix Recommendation model system.ipynb  # Original exploratory notebook (superseded by build_model.py)
├── tmdb_5000_movies.xls                # TMDB movies CSV dataset
├── tmdb_5000_credits.xls               # TMDB credits CSV dataset
└── requirements.txt                    # Runtime dependencies
```

## Setup & Running Locally

1. **Clone the repository:**

   ```bash
   git clone https://github.com/DigarSingh/Netflix-Movie-Recommendation-System.git
   cd Netflix-Movie-Recommendation-System
   ```

2. **Install runtime dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

3. **Configure optional API keys (for IMDb ratings, awards, & direct YouTube trailers):**

   Create `.streamlit/secrets.toml` (or export `OMDB_API_KEY` / `TMDB_API_KEY` as environment variables):

   ```toml
   OMDB_API_KEY = "your-omdb-key"
   TMDB_API_KEY = "your-tmdb-key"
   ```

   > Without API keys, the app automatically falls back to IMDb's public catalog CDN for posters (and built-in title cards when offline). Adding `OMDB_API_KEY` / `TMDB_API_KEY` unlocks IMDb ratings, MPAA/awards metadata, and direct YouTube trailer links.

4. **Launch the app:**

   ```bash
   streamlit run app.py
   ```

## Rebuilding the Recommendation Artifacts

To regenerate `artifacts/movies_catalog.json.gz` and `artifacts/similarity_topk.npz` from the TMDB files:

```bash
python build_model.py
```

Optional semantic embedding blend (requires `sentence-transformers`):

```bash
python build_model.py --use-embeddings --embedding-model all-MiniLM-L6-v2
```

## Deploying to Streamlit Community Cloud

1. Push the repository to GitHub (`artifacts/` is `~3.5 MB` total, so no Git LFS setup is needed).
2. In Streamlit Community Cloud, set the main file path to `app.py`.
3. Under **App settings -> Secrets**, add:

   ```toml
   OMDB_API_KEY = "your-omdb-key"
   TMDB_API_KEY = "your-tmdb-key"
   ```

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

---

### Made by Digar

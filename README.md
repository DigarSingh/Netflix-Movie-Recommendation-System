# Netflix Movie Recommendation System

A content- and quality-aware movie recommendation system built on the TMDB 5000 dataset using Python, FastAPI, NumPy, and vanilla HTML/CSS/JS, configured for Vercel.

![Netflix Movie Recommendation](https://img.shields.io/badge/Netflix-Movie%20Recommender-red)
![Python](https://img.shields.io/badge/Python-3.12+-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-Vercel%20Ready-green)

## Overview

This application recommends movies by combining weighted metadata similarity (genres, directors, top cast, and keywords), cleaned/stemmed narrative TF-IDF similarity (title, tagline, overview), and an adjustable IMDb-style weighted quality blend.

## Features

- **Centered Natural Search & Disambiguation:** Text search input over all **4,803 unique TMDB titles** with typo tolerance (e.g., `incepton` -> `Inception`) and inline disambiguation chips for colliding titles (`Batman (1989)` vs `Batman (1966)`).
- **Interactive Discovery:** One-click quick picks, **Surprise me** random recommendation, **Discover Movies** browse view (`Popular`, `Top Rated`, `Newest`), and **"More like this"** pivoting on every card.
- **Explainable Recommendations:** Every pick shows relative fit %, TMDB/IMDb ratings, and why it matched (shared director, cast, genres, or themes).
- **Filtering & Tuning:** Filter by genre, release year range, minimum TMDB rating, number of picks (`5` / `10` / `15`), and a **Quality boost** slider.
- **Persistent Watchlist & Links:** Save favorites in browser `localStorage` with one-click CSV export, plus direct links to TMDB, IMDb, and trailers.
- **Lightweight Serverless Footprint:** Precomputed top-150 neighbor table (`artifacts/similarity_topk.npz`, ~2.05 MB) and compressed metadata catalog (`artifacts/movies_catalog.json.gz`, ~1.46 MB) run via FastAPI + NumPy without heavy build/ML packages at runtime.

## Project Structure

```text
.
├── app.py                              # FastAPI entrypoint exported for Vercel (@app)
├── recommender.py                      # Core search, filter, and recommendation engine
├── posters.py                          # Concurrent OMDb/TMDB/IMDb poster & trailer client
├── build_model.py                      # Offline CLI pipeline to rebuild artifacts/
├── vercel.json                         # Vercel bundle exclusions for data/build files
├── public/
│   ├── index.html                      # Static frontend shell (served from Vercel CDN)
│   ├── styles.css                      # Dark cinema UI styles
│   └── app.js                          # Interactive client state, filters, and watchlist
├── artifacts/
│   ├── movies_catalog.json.gz          # Enriched 4,803-movie catalog (~1.46 MB)
│   └── similarity_topk.npz             # Top-150 neighbor indices & scores (~2.05 MB)
├── Netflix Recommendation model system.ipynb  # Original exploratory notebook
├── tmdb_5000_movies.xls                # TMDB movies CSV dataset
├── tmdb_5000_credits.xls               # TMDB credits CSV dataset
└── requirements.txt                    # Lean Vercel runtime dependencies
```

## Deploying to Vercel

1. Push the repository to GitHub (`DigarSingh/Netflix-Movie-Recommendation-System`).
2. Import the repository in **Vercel** (`Framework Preset`: Other / auto-detected Python FastAPI, root directory `.`).
3. *(Optional)* In **Project Settings -> Environment Variables**, add:
   - `OMDB_API_KEY` — unlocks IMDb ratings, MPAA rating, and awards metadata
   - `TMDB_API_KEY` — unlocks TMDB high-res posters and direct official YouTube trailers

   > Without API keys, the app automatically fetches movie posters from IMDb's public catalog CDN (and falls back to clean title cards offline).

## Running Locally

1. **Install runtime dependencies:**

   ```bash
   pip install -r requirements.txt
   ```

2. **Launch FastAPI locally:**

   ```bash
   uvicorn app:app --reload
   ```

   Open `http://127.0.0.1:8000` in your browser.

## Rebuilding the Recommendation Artifacts

To regenerate `artifacts/movies_catalog.json.gz` and `artifacts/similarity_topk.npz` from the TMDB files (requires `pandas`, `scikit-learn`, and `nltk`):

```bash
python build_model.py
```

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.

---

### Made by Digar

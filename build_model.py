"""Offline pipeline to build compact, enriched movie recommendation artifacts."""

from __future__ import annotations

import argparse
import ast
import gzip
import json
import re
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from nltk.stem import PorterStemmer
from sklearn.feature_extraction.text import TfidfVectorizer

DEFAULT_MOVIES_PATH = Path("tmdb_5000_movies.xls")
DEFAULT_CREDITS_PATH = Path("tmdb_5000_credits.xls")
DEFAULT_OUTPUT_DIR = Path("artifacts")
DEFAULT_TOP_K = 150

_STEMMER = PorterStemmer()
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")
_SPACE_RE = re.compile(r"\s+")


def _safe_parse_list(raw: Any) -> list[dict[str, Any]]:
    """Parse a JSON-like list column safely, returning an empty list on missing/invalid data."""
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        return []
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, dict)]
    text = str(raw).strip()
    if not text:
        return []
    try:
        parsed = ast.literal_eval(text)
    except (ValueError, SyntaxError):
        return []
    if not isinstance(parsed, list):
        return []
    return [item for item in parsed if isinstance(item, dict)]


def _extract_names(raw: Any, limit: int | None = None) -> list[str]:
    """Extract ordered 'name' fields from a TMDB metadata list."""
    items = _safe_parse_list(raw)
    names: list[str] = []
    for item in items:
        name = str(item.get("name", "")).strip()
        if name:
            names.append(name)
            if limit is not None and len(names) >= limit:
                break
    return names


def _extract_directors(raw: Any) -> list[str]:
    """Extract unique director names from TMDB crew entries."""
    items = _safe_parse_list(raw)
    directors: list[str] = []
    for item in items:
        if item.get("job") == "Director":
            name = str(item.get("name", "")).strip()
            if name and name not in directors:
                directors.append(name)
    return directors


def _parse_year(raw: Any) -> int | None:
    """Extract a 4-digit release year from a date string."""
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        return None
    text = str(raw).strip()
    if len(text) >= 4 and text[:4].isdigit():
        return int(text[:4])
    return None


def _parse_int(raw: Any) -> int | None:
    """Safely convert numeric values to int, returning None for NaN/missing."""
    if raw is None or (isinstance(raw, float) and np.isnan(raw)):
        return None
    try:
        return int(round(float(raw)))
    except (TypeError, ValueError):
        return None


def _clean_and_stem(text: str) -> str:
    """Normalize punctuation and apply Porter stemming for narrative text."""
    cleaned = _NON_ALNUM_RE.sub(" ", text.lower())
    tokens = [_STEMMER.stem(tok) for tok in cleaned.split() if len(tok) > 1]
    return " ".join(tokens)


def _collapse_token(value: str) -> str:
    """Collapse spaces and punctuation so multi-word names act as single atomic tokens."""
    return _SPACE_RE.sub("", _NON_ALNUM_RE.sub("", value.lower()))


def _build_metadata_doc(
    genres: list[str],
    directors: list[str],
    cast: list[str],
    keywords: list[str],
) -> str:
    """Construct weighted metadata tokens emphasizing genres, directors, cast, and keywords."""
    tokens: list[str] = []
    tokens.extend(_collapse_token(g) for g in genres for _ in range(3))
    tokens.extend(_collapse_token(d) for d in directors for _ in range(3))
    tokens.extend(_collapse_token(c) for c in cast[:6] for _ in range(2))
    tokens.extend(_collapse_token(k) for k in keywords[:20] for _ in range(2))
    return " ".join(t for t in tokens if t)


def load_and_prepare_catalog(
    movies_path: Path,
    credits_path: Path,
) -> list[dict[str, Any]]:
    """Load raw TMDB CSV datasets, deduplicate via ID merge, and extract clean movie records."""
    movies = pd.read_csv(movies_path)
    credits_df = pd.read_csv(credits_path)

    merged = movies.merge(
        credits_df[["movie_id", "cast", "crew"]],
        left_on="id",
        right_on="movie_id",
        how="inner",
    )
    merged = merged.drop_duplicates(subset=["id"]).reset_index(drop=True)

    vote_avg_series = pd.to_numeric(merged["vote_average"], errors="coerce").fillna(0.0)
    vote_cnt_series = pd.to_numeric(merged["vote_count"], errors="coerce").fillna(0.0)
    mean_vote = float(vote_avg_series.mean()) if len(vote_avg_series) else 0.0
    min_votes = max(1.0, float(vote_cnt_series.quantile(0.60)) if len(vote_cnt_series) else 1.0)

    records: list[dict[str, Any]] = []
    seen_display_titles: dict[str, int] = {}

    for row in merged.to_dict(orient="records"):
        movie_id = int(row["id"])
        title = str(row.get("title") or row.get("original_title") or f"Movie {movie_id}").strip()
        year = _parse_year(row.get("release_date"))
        base_display = f"{title} ({year})" if year is not None else title
        if base_display in seen_display_titles:
            display_title = f"{base_display} [{movie_id}]"
        else:
            seen_display_titles[base_display] = movie_id
            display_title = base_display

        genres = _extract_names(row.get("genres"))
        keywords = _extract_names(row.get("keywords"), limit=25)
        cast = _extract_names(row.get("cast"), limit=8)
        directors = _extract_directors(row.get("crew"))

        raw_overview = row.get("overview")
        overview = "" if pd.isna(raw_overview) else str(raw_overview).strip()
        raw_tagline = row.get("tagline")
        tagline = "" if pd.isna(raw_tagline) else str(raw_tagline).strip()

        vote_average = round(float(row.get("vote_average") or 0.0), 1)
        vote_count = int(float(row.get("vote_count") or 0))
        popularity = round(float(row.get("popularity") or 0.0), 2)
        weighted_rating = (vote_count / (vote_count + min_votes)) * vote_average + (
            min_votes / (vote_count + min_votes)
        ) * mean_vote
        quality_score = round(min(1.0, max(0.0, weighted_rating / 10.0)), 4)

        records.append(
            {
                "movie_id": movie_id,
                "title": title,
                "display_title": display_title,
                "year": year,
                "genres": genres,
                "keywords": keywords,
                "cast": cast,
                "directors": directors,
                "overview": overview,
                "tagline": tagline,
                "runtime": _parse_int(row.get("runtime")),
                "vote_average": vote_average,
                "vote_count": vote_count,
                "weighted_rating": round(weighted_rating, 2),
                "quality_score": quality_score,
                "popularity": popularity,
                "original_language": str(row.get("original_language") or "").strip(),
            }
        )

    return records


def compute_topk_similarity(
    records: list[dict[str, Any]],
    top_k: int = DEFAULT_TOP_K,
    use_embeddings: bool = False,
    embedding_model: str = "all-MiniLM-L6-v2",
) -> tuple[np.ndarray, np.ndarray]:
    """Compute weighted TF-IDF metadata + narrative similarity and extract top-K neighbors."""
    if len(records) < 2:
        raise ValueError("Need at least 2 movies to compute similarity.")

    meta_docs = [
        _build_metadata_doc(
            genres=rec["genres"],
            directors=rec["directors"],
            cast=rec["cast"],
            keywords=rec["keywords"],
        )
        or _collapse_token(rec["title"])
        for rec in records
    ]
    narr_docs = [
        _clean_and_stem(f"{rec['title']} {rec['tagline']} {rec['overview']}")
        or _collapse_token(rec["title"])
        for rec in records
    ]

    meta_vec = TfidfVectorizer(lowercase=True, min_df=1)
    x_meta = meta_vec.fit_transform(meta_docs)

    min_df = 2 if len(records) >= 20 else 1
    narr_vec = TfidfVectorizer(
        stop_words="english",
        ngram_range=(1, 2),
        min_df=min_df,
        max_features=12000,
        sublinear_tf=True,
    )
    x_narr = narr_vec.fit_transform(narr_docs)

    sim_meta = (x_meta @ x_meta.T).toarray().astype(np.float32)
    sim_narr = (x_narr @ x_narr.T).toarray().astype(np.float32)
    sim_matrix = 0.60 * sim_meta + 0.40 * sim_narr

    if use_embeddings:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(embedding_model)
        texts = [
            f"{rec['title']}. Genres: {', '.join(rec['genres'])}. Overview: {rec['overview']}"
            for rec in records
        ]
        emb = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        sim_emb = (emb @ emb.T).astype(np.float32)
        sim_emb = np.clip(sim_emb, 0.0, 1.0)
        sim_matrix = 0.45 * sim_meta + 0.25 * sim_narr + 0.30 * sim_emb

    if top_k < 1:
        raise ValueError("top_k must be at least 1.")
    np.fill_diagonal(sim_matrix, -1.0)
    n_movies = len(records)
    k = min(top_k, n_movies - 1)

    # Partial sort first for O(N * K log K) instead of full O(N^2 log N).
    part_idx = np.argpartition(sim_matrix, -k, axis=1)[:, -k:]
    row_indices = np.arange(n_movies)[:, None]
    part_scores = sim_matrix[row_indices, part_idx]
    order = np.argsort(-part_scores, axis=1)

    idx_dtype = np.uint16 if n_movies <= 65535 else np.uint32
    topk_indices = part_idx[row_indices, order].astype(idx_dtype)
    topk_scores = np.clip(part_scores[row_indices, order], 0.0, 1.0).astype(np.float16)
    return topk_indices, topk_scores


def build_artifacts(
    movies_path: Path = DEFAULT_MOVIES_PATH,
    credits_path: Path = DEFAULT_CREDITS_PATH,
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    top_k: int = DEFAULT_TOP_K,
    use_embeddings: bool = False,
    embedding_model: str = "all-MiniLM-L6-v2",
) -> tuple[Path, Path]:
    """Build and write compact catalog and top-K similarity artifacts to output_dir."""
    t0 = time.perf_counter()
    output_dir.mkdir(parents=True, exist_ok=True)

    records = load_and_prepare_catalog(movies_path, credits_path)
    indices, scores = compute_topk_similarity(
        records,
        top_k=top_k,
        use_embeddings=use_embeddings,
        embedding_model=embedding_model,
    )

    catalog_path = output_dir / "movies_catalog.json.gz"
    sim_path = output_dir / "similarity_topk.npz"

    with gzip.open(catalog_path, "wt", encoding="utf-8") as fh:
        json.dump(records, fh, ensure_ascii=False, separators=(",", ":"))

    np.savez_compressed(sim_path, indices=indices, scores=scores)

    elapsed = time.perf_counter() - t0
    catalog_mb = catalog_path.stat().st_size / (1024 * 1024)
    sim_mb = sim_path.stat().st_size / (1024 * 1024)
    print(
        f"Built {len(records)} movies (top-{indices.shape[1]}) in {elapsed:.2f}s -> "
        f"{catalog_path} ({catalog_mb:.2f} MB), {sim_path} ({sim_mb:.2f} MB)"
    )
    return catalog_path, sim_path


def main() -> None:
    """CLI entrypoint for regenerating movie recommendation artifacts."""
    parser = argparse.ArgumentParser(description="Build movie recommender artifacts.")
    parser.add_argument("--movies-path", type=Path, default=DEFAULT_MOVIES_PATH)
    parser.add_argument("--credits-path", type=Path, default=DEFAULT_CREDITS_PATH)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--use-embeddings", action="store_true")
    parser.add_argument("--embedding-model", type=str, default="all-MiniLM-L6-v2")
    args = parser.parse_args()

    build_artifacts(
        movies_path=args.movies_path,
        credits_path=args.credits_path,
        output_dir=args.output_dir,
        top_k=args.top_k,
        use_embeddings=args.use_embeddings,
        embedding_model=args.embedding_model,
    )


if __name__ == "__main__":
    main()

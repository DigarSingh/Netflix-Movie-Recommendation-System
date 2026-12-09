"""FastAPI backend entrypoint for Vercel and local serving."""

from __future__ import annotations

import os
import threading
import time
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from posters import MovieEnrichment, fetch_enrichments_batch
from recommender import MovieCatalog, MovieRecord, Recommendation, load_catalog

BASE_DIR = Path(__file__).resolve().parent
ARTIFACTS_DIR = BASE_DIR / "artifacts"
PUBLIC_DIR = BASE_DIR / "public"
SECRETS_PATH = BASE_DIR / ".streamlit" / "secrets.toml"

QUICK_PICKS = (
    "Inception (2010)",
    "The Dark Knight (2008)",
    "Interstellar (2014)",
    "Avatar (2009)",
    "Toy Story (1995)",
    "The Godfather (1972)",
)

_ENRICHMENT_TTL_SECONDS = 3600.0
_ENRICHMENT_MAX_ITEMS = 2048
_enrichment_cache: dict[tuple[int, bool, bool], tuple[float, MovieEnrichment]] = {}
_cache_lock = threading.Lock()

app = FastAPI(title="Netflix Movie Recommender", version="2.0.0")


@lru_cache(maxsize=1)
def _get_catalog() -> MovieCatalog:
    return load_catalog(artifacts_dir=ARTIFACTS_DIR)


def _read_api_keys() -> tuple[str, str]:
    """Read optional OMDb/TMDB keys from environment or local .streamlit/secrets.toml."""
    omdb = os.getenv("OMDB_API_KEY", "").strip()
    tmdb = os.getenv("TMDB_API_KEY", "").strip()
    if (not omdb or not tmdb) and SECRETS_PATH.exists():
        try:
            with SECRETS_PATH.open("rb") as fh:
                secrets = tomllib.load(fh)
            if not omdb:
                omdb = str(secrets.get("OMDB_API_KEY") or "").strip()
            if not tmdb:
                tmdb = str(secrets.get("TMDB_API_KEY") or "").strip()
        except Exception:
            pass
    return omdb, tmdb


def _get_enrichments_cached(movies: list[MovieRecord]) -> dict[int, MovieEnrichment]:
    if not movies:
        return {}
    omdb_key, tmdb_key = _read_api_keys()
    has_omdb = bool(omdb_key)
    has_tmdb = bool(tmdb_key)
    now = time.monotonic()

    results: dict[int, MovieEnrichment] = {}
    missing: list[tuple[int, str, int | None]] = []

    with _cache_lock:
        for movie in movies:
            cache_key = (movie.movie_id, has_omdb, has_tmdb)
            entry = _enrichment_cache.get(cache_key)
            if entry is not None and (now - entry[0]) < _ENRICHMENT_TTL_SECONDS:
                results[movie.movie_id] = entry[1]
            else:
                missing.append((movie.movie_id, movie.title, movie.year))

    if missing:
        fetched = fetch_enrichments_batch(
            missing,
            omdb_api_key=omdb_key,
            tmdb_api_key=tmdb_key,
        )
        results.update(fetched)
        with _cache_lock:
            if len(_enrichment_cache) > _ENRICHMENT_MAX_ITEMS:
                _enrichment_cache.clear()
            ts = time.monotonic()
            for movie_id, enrichment in fetched.items():
                _enrichment_cache[(movie_id, has_omdb, has_tmdb)] = (ts, enrichment)

    return results


def _parse_genres(genres: list[str] | None) -> list[str] | None:
    if not genres:
        return None
    parsed: list[str] = []
    for item in genres:
        for part in item.split(","):
            cleaned = part.strip()
            if cleaned and cleaned not in parsed:
                parsed.append(cleaned)
    return parsed or None


def _format_why(rec: Recommendation) -> str:
    if rec.shared_directors:
        return f"Director: {', '.join(rec.shared_directors[:2])}"
    if rec.shared_cast:
        return f"Cast: {', '.join(rec.shared_cast[:2])}"
    if rec.shared_genres:
        return f"Genres: {', '.join(rec.shared_genres[:2])}"
    if rec.shared_keywords:
        return f"Themes: {', '.join(rec.shared_keywords[:2])}"
    return "Similar plot & tone"


def _serialize_enrichment(enrichment: MovieEnrichment | None) -> dict[str, Any] | None:
    if enrichment is None:
        return None
    return {
        "poster_url": enrichment.poster_url,
        "imdb_rating": enrichment.imdb_rating,
        "imdb_id": enrichment.imdb_id,
        "rated": enrichment.rated,
        "awards": enrichment.awards,
        "trailer_url": enrichment.trailer_url,
        "tmdb_url": enrichment.tmdb_url,
        "imdb_url": enrichment.imdb_url,
        "is_fallback_poster": enrichment.is_fallback_poster,
    }


def _serialize_movie(
    movie: MovieRecord,
    enrichment: MovieEnrichment | None = None,
) -> dict[str, Any]:
    return {
        "movie_id": movie.movie_id,
        "title": movie.title,
        "display_title": movie.display_title,
        "year": movie.year,
        "genres": list(movie.genres),
        "cast": list(movie.cast[:5]),
        "directors": list(movie.directors),
        "overview": movie.overview,
        "tagline": movie.tagline,
        "runtime": movie.runtime,
        "vote_average": movie.vote_average,
        "vote_count": movie.vote_count,
        "weighted_rating": movie.weighted_rating,
        "popularity": movie.popularity,
        "enrichment": _serialize_enrichment(enrichment),
    }


def _build_recommend_payload(
    catalog: MovieCatalog,
    movie: MovieRecord,
    top_n: int,
    genres: list[str] | None,
    min_rating: float,
    year_range: tuple[int, int] | None,
    quality_weight: float,
    alternatives: list[MovieRecord] | None = None,
) -> dict[str, Any]:
    result = catalog.recommend(
        movie.movie_id,
        top_n=top_n,
        genres=genres,
        min_rating=min_rating,
        year_range=year_range,
        quality_weight=quality_weight,
        allow_fuzzy=False,
    )
    recs = result.recommendations if result else []
    movies_to_enrich = [movie] + [r.movie for r in recs]
    enrichments = _get_enrichments_cached(movies_to_enrich)
    max_content = max((r.content_score for r in recs), default=0.0)

    serialized_recs: list[dict[str, Any]] = []
    for rec in recs:
        fit_pct = (
            min(99, max(1, round((rec.content_score / max_content) * 98)))
            if max_content > 0
            else rec.match_percent
        )
        serialized_recs.append(
            {
                "movie": _serialize_movie(rec.movie, enrichments.get(rec.movie.movie_id)),
                "fit_percent": fit_pct,
                "content_score": rec.content_score,
                "reason": _format_why(rec),
                "shared_genres": list(rec.shared_genres),
                "shared_directors": list(rec.shared_directors),
                "shared_cast": list(rec.shared_cast),
            }
        )

    alt_list = [
        {"movie_id": m.movie_id, "display_title": m.display_title}
        for m in (alternatives or [])
        if m.movie_id != movie.movie_id
    ]

    return {
        "found": True,
        "source": _serialize_movie(movie, enrichments.get(movie.movie_id)),
        "recommendations": serialized_recs,
        "total_filtered_candidates": result.total_filtered_candidates if result else 0,
        "alternatives": alt_list,
    }


@app.get("/api/health")
def health() -> dict[str, Any]:
    """Readiness check confirming catalog artifacts loaded cleanly."""
    catalog = _get_catalog()
    return {"status": "ok", "catalog_size": len(catalog)}


@app.get("/api/meta")
def meta() -> dict[str, Any]:
    """Return catalog filter bounds, genres, and quick-pick movies."""
    catalog = _get_catalog()
    quick_picks: list[dict[str, Any]] = []
    for label in QUICK_PICKS:
        idx = catalog.resolve_index(label, allow_fuzzy=False)
        if idx is not None:
            m = catalog.movies[idx]
            quick_picks.append({"movie_id": m.movie_id, "title": m.title})

    return {
        "total_movies": len(catalog),
        "genres": catalog.all_genres,
        "year_bounds": list(catalog.year_bounds),
        "quick_picks": quick_picks,
    }


@app.get("/api/browse")
def browse(
    sort_by: Literal["popularity", "rating", "year"] = "popularity",
    genres: Annotated[list[str] | None, Query()] = None,
    min_rating: Annotated[float, Query(ge=0.0, le=10.0)] = 0.0,
    year_min: int | None = None,
    year_max: int | None = None,
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
) -> dict[str, Any]:
    """Browse top films filtered by genre, release year, and minimum rating."""
    catalog = _get_catalog()
    min_y, max_y = catalog.year_bounds
    year_range = (
        year_min if year_min is not None else min_y,
        year_max if year_max is not None else max_y,
    )
    items = catalog.browse_movies(
        genres=_parse_genres(genres),
        min_rating=min_rating,
        year_range=year_range,
        sort_by=sort_by,
        limit=limit,
    )
    enrichments = _get_enrichments_cached(items)
    return {
        "items": [_serialize_movie(m, enrichments.get(m.movie_id)) for m in items],
        "count": len(items),
    }


@app.get("/api/search")
def search(
    q: Annotated[str, Query(max_length=120)] = "",
    limit: Annotated[int, Query(ge=1, le=20)] = 6,
) -> dict[str, Any]:
    """Search movies by exact, partial, or fuzzy title match."""
    catalog = _get_catalog()
    matches = catalog.search_movies(q, limit=limit)
    return {
        "query": q,
        "matches": [
            {
                "movie_id": m.movie.movie_id,
                "title": m.movie.title,
                "display_title": m.movie.display_title,
                "year": m.movie.year,
                "vote_average": m.movie.vote_average,
                "score": m.score,
            }
            for m in matches
        ],
    }


@app.get("/api/recommend")
def recommend(
    movie_id: int | None = None,
    q: str | None = None,
    top_n: Annotated[int, Query(ge=1, le=25)] = 5,
    quality_weight: Annotated[float, Query(ge=0.0, le=0.5)] = 0.15,
    genres: Annotated[list[str] | None, Query()] = None,
    min_rating: Annotated[float, Query(ge=0.0, le=10.0)] = 0.0,
    year_min: int | None = None,
    year_max: int | None = None,
) -> dict[str, Any]:
    """Recommend similar movies for a movie_id or search title query."""
    catalog = _get_catalog()
    min_y, max_y = catalog.year_bounds
    year_range = (
        year_min if year_min is not None else min_y,
        year_max if year_max is not None else max_y,
    )
    parsed_genres = _parse_genres(genres)

    target_movie: MovieRecord | None = None
    alternatives: list[MovieRecord] = []

    if movie_id is not None:
        target_movie = catalog.get_by_id(movie_id)
        if target_movie is None:
            raise HTTPException(status_code=404, detail=f"Movie {movie_id} not found.")
    elif q is not None and q.strip():
        matches = catalog.search_movies(q.strip(), limit=5)
        if not matches:
            q_clean = q.strip()
            return {
                "found": False,
                "message": (
                    f'No movie found matching "{q_clean}". Check the spelling or try a pick below.'
                ),
            }
        target_movie = matches[0].movie
        alternatives = [m.movie for m in matches[1:5]]
    else:
        raise HTTPException(status_code=400, detail="Provide either movie_id or q.")

    return _build_recommend_payload(
        catalog=catalog,
        movie=target_movie,
        top_n=top_n,
        genres=parsed_genres,
        min_rating=min_rating,
        year_range=year_range,
        quality_weight=quality_weight,
        alternatives=alternatives,
    )


@app.get("/api/surprise")
def surprise(
    top_n: Annotated[int, Query(ge=1, le=25)] = 5,
    quality_weight: Annotated[float, Query(ge=0.0, le=0.5)] = 0.15,
    genres: Annotated[list[str] | None, Query()] = None,
    min_rating: Annotated[float, Query(ge=0.0, le=10.0)] = 6.0,
    year_min: int | None = None,
    year_max: int | None = None,
) -> dict[str, Any]:
    """Pick a random well-reviewed movie matching filters and return its recommendations."""
    catalog = _get_catalog()
    min_y, max_y = catalog.year_bounds
    year_range = (
        year_min if year_min is not None else min_y,
        year_max if year_max is not None else max_y,
    )
    parsed_genres = _parse_genres(genres)
    pick = catalog.random_movie(
        genres=parsed_genres,
        min_rating=max(6.0, min_rating),
        year_range=year_range,
    )
    if pick is None:
        return {
            "found": False,
            "message": "No films matched your current filters for a random pick.",
        }

    return _build_recommend_payload(
        catalog=catalog,
        movie=pick,
        top_n=top_n,
        genres=parsed_genres,
        min_rating=min_rating,
        year_range=year_range,
        quality_weight=quality_weight,
    )


# On Vercel, public/** is served natively by the CDN edge; locally, serve it via FastAPI.
if not os.getenv("VERCEL") and PUBLIC_DIR.is_dir():

    @app.get("/", include_in_schema=False)
    def _serve_index() -> FileResponse:
        return FileResponse(PUBLIC_DIR / "index.html")

    app.mount("/", StaticFiles(directory=str(PUBLIC_DIR), html=True), name="public")

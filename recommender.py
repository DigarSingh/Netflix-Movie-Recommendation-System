"""Core movie recommendation, search, filtering, and discovery engine."""

from __future__ import annotations

import difflib
import gzip
import json
import pickle
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np

DEFAULT_ARTIFACTS_DIR = Path("artifacts")
DEFAULT_CATALOG_FILE = "movies_catalog.json.gz"
DEFAULT_SIMILARITY_FILE = "similarity_topk.npz"


@dataclass(frozen=True, slots=True)
class MovieRecord:
    """Structured metadata for a single movie in the catalog."""

    movie_id: int
    title: str
    display_title: str
    year: int | None
    genres: tuple[str, ...]
    keywords: tuple[str, ...]
    cast: tuple[str, ...]
    directors: tuple[str, ...]
    overview: str
    tagline: str
    runtime: int | None
    vote_average: float
    vote_count: int
    weighted_rating: float
    quality_score: float
    popularity: float
    original_language: str


@dataclass(frozen=True, slots=True)
class Recommendation:
    """A recommended movie with similarity metrics and match explanations."""

    movie: MovieRecord
    content_score: float
    blended_score: float
    match_percent: int
    shared_genres: tuple[str, ...]
    shared_directors: tuple[str, ...]
    shared_cast: tuple[str, ...]
    shared_keywords: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SearchMatch:
    """A movie title search result ranked by match quality."""

    movie: MovieRecord
    score: float


@dataclass(frozen=True, slots=True)
class RecommendationResult:
    """Full response returned by recommend(), including matched source and filter count."""

    source: MovieRecord
    recommendations: list[Recommendation]
    total_filtered_candidates: int


@dataclass
class MovieCatalog:
    """In-memory catalog and similarity lookup table."""

    movies: list[MovieRecord]
    indices: np.ndarray
    scores: np.ndarray
    is_full_matrix: bool = False
    _by_id: dict[int, int] = field(init=False, repr=False)
    _by_display_title: dict[str, int] = field(init=False, repr=False)
    _by_title: dict[str, list[int]] = field(init=False, repr=False)
    _max_popularity: float = field(init=False, repr=False)
    all_genres: list[str] = field(init=False)
    display_titles: list[str] = field(init=False)
    year_bounds: tuple[int, int] = field(init=False)

    def __post_init__(self) -> None:
        self._by_id = {}
        self._by_display_title = {}
        self._by_title = {}
        genre_set: set[str] = set()
        years: list[int] = []
        max_pop = 1.0

        for idx, movie in enumerate(self.movies):
            self._by_id[movie.movie_id] = idx
            self._by_display_title[movie.display_title.lower()] = idx
            self._by_title.setdefault(movie.title.lower(), []).append(idx)
            genre_set.update(movie.genres)
            if movie.year is not None:
                years.append(movie.year)
            if movie.popularity > max_pop:
                max_pop = movie.popularity

        # Disambiguate duplicate titles by preferring higher vote count / popularity.
        for title_key, row_indices in self._by_title.items():
            if len(row_indices) > 1:
                row_indices.sort(
                    key=lambda i: (self.movies[i].vote_count, self.movies[i].popularity),
                    reverse=True,
                )
            self._by_title[title_key] = row_indices

        self._max_popularity = max_pop
        self.all_genres = sorted(genre_set)
        self.display_titles = [m.display_title for m in self.movies]
        self.year_bounds = (min(years), max(years)) if years else (1900, 2025)

    def __len__(self) -> int:
        return len(self.movies)

    def get_by_id(self, movie_id: int) -> MovieRecord | None:
        """Return a MovieRecord by TMDB movie_id, if present."""
        idx = self._by_id.get(movie_id)
        return self.movies[idx] if idx is not None else None

    def resolve_index(self, query: str | int, allow_fuzzy: bool = False) -> int | None:
        """Resolve a movie_id, display_title, exact title, or optional fuzzy title to row index."""
        if isinstance(query, int):
            return self._by_id.get(query)

        cleaned = query.strip()
        if not cleaned:
            return None
        lowered = cleaned.lower()

        if lowered in self._by_display_title:
            return self._by_display_title[lowered]

        if lowered in self._by_title:
            return self._by_title[lowered][0]

        if allow_fuzzy:
            matches = self.search_movies(cleaned, limit=1)
            if matches and matches[0].score >= 0.55:
                return self._by_id.get(matches[0].movie.movie_id)

        return None

    def search_movies(self, query: str, limit: int = 10) -> list[SearchMatch]:
        """Search movies by exact, prefix, substring, and fuzzy title matching."""
        cleaned = query.strip().lower()
        if not cleaned:
            popular = self.browse_movies(sort_by="popularity", limit=limit)
            return [SearchMatch(movie=m, score=1.0) for m in popular]

        scored: list[tuple[float, int, MovieRecord]] = []
        for movie in self.movies:
            title_l = movie.title.lower()
            display_l = movie.display_title.lower()
            pop_boost = 0.05 * (movie.popularity / self._max_popularity)

            if cleaned in (title_l, display_l):
                score = 1.0 + pop_boost
            elif title_l.startswith(cleaned) or display_l.startswith(cleaned):
                score = 0.90 + pop_boost
            elif cleaned in title_l or cleaned in display_l:
                score = 0.80 + pop_boost
            else:
                ratio = difflib.SequenceMatcher(None, cleaned, title_l).ratio()
                if ratio < 0.52:
                    continue
                score = ratio * 0.78 + pop_boost

            scored.append((score, movie.vote_count, movie))

        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [SearchMatch(movie=m, score=round(s, 4)) for s, _, m in scored[:limit]]

    def _passes_filters(
        self,
        movie: MovieRecord,
        genres: list[str] | None,
        min_rating: float,
        year_range: tuple[int, int] | None,
    ) -> bool:
        if genres and not any(g in movie.genres for g in genres):
            return False
        if min_rating > 0.0 and movie.vote_average < min_rating:
            return False
        if year_range is not None:
            start_y, end_y = year_range
            if movie.year is None or movie.year < start_y or movie.year > end_y:
                return False
        return True

    def recommend(
        self,
        query: str | int,
        top_n: int = 5,
        genres: list[str] | None = None,
        min_rating: float = 0.0,
        year_range: tuple[int, int] | None = None,
        quality_weight: float = 0.15,
        allow_fuzzy: bool = True,
    ) -> RecommendationResult | None:
        """Recommend top_n movies similar to query, applying optional filters and quality blend."""
        if top_n <= 0:
            raise ValueError("top_n must be positive.")

        src_idx = self.resolve_index(query, allow_fuzzy=allow_fuzzy)
        if src_idx is None:
            return None

        source = self.movies[src_idx]
        q_weight = min(1.0, max(0.0, quality_weight))

        if self.is_full_matrix:
            row_scores = self.scores[src_idx]
            cand_pairs = [
                (int(idx), float(score)) for idx, score in enumerate(row_scores) if idx != src_idx
            ]
        else:
            cand_indices = self.indices[src_idx]
            cand_scores = self.scores[src_idx]
            cand_pairs = [
                (int(idx), float(score))
                for idx, score in zip(cand_indices, cand_scores, strict=True)
                if int(idx) != src_idx
            ]

        candidates: list[Recommendation] = []
        for cand_idx, raw_score in cand_pairs:
            cand = self.movies[cand_idx]
            if not self._passes_filters(cand, genres, min_rating, year_range):
                continue

            content_score = min(1.0, max(0.0, raw_score))
            blended_score = (1.0 - q_weight) * content_score + q_weight * cand.quality_score
            match_pct = max(1, min(99, round(content_score * 100))) if content_score > 0.0 else 0
            candidates.append(
                Recommendation(
                    movie=cand,
                    content_score=round(content_score, 4),
                    blended_score=round(blended_score, 4),
                    match_percent=match_pct,
                    shared_genres=tuple(g for g in source.genres if g in cand.genres),
                    shared_directors=tuple(d for d in source.directors if d in cand.directors),
                    shared_cast=tuple(c for c in source.cast if c in cand.cast)[:3],
                    shared_keywords=tuple(k for k in source.keywords if k in cand.keywords)[:3],
                )
            )

        candidates.sort(
            key=lambda rec: (rec.blended_score, rec.content_score, rec.movie.popularity),
            reverse=True,
        )
        return RecommendationResult(
            source=source,
            recommendations=candidates[:top_n],
            total_filtered_candidates=len(candidates),
        )

    def browse_movies(
        self,
        genres: list[str] | None = None,
        min_rating: float = 0.0,
        year_range: tuple[int, int] | None = None,
        sort_by: Literal["popularity", "rating", "year"] = "popularity",
        limit: int = 10,
    ) -> list[MovieRecord]:
        """Browse catalog movies matching filters, sorted by popularity, rating, or release year."""
        filtered = [
            m for m in self.movies if self._passes_filters(m, genres, min_rating, year_range)
        ]

        if sort_by == "rating":
            filtered.sort(key=lambda m: (m.weighted_rating, m.vote_count), reverse=True)
        elif sort_by == "year":
            filtered.sort(key=lambda m: (m.year or 0, m.popularity), reverse=True)
        else:
            filtered.sort(key=lambda m: (m.popularity, m.vote_count), reverse=True)

        return filtered[:limit]

    def random_movie(
        self,
        genres: list[str] | None = None,
        min_rating: float = 6.0,
        year_range: tuple[int, int] | None = None,
        min_votes: int = 50,
        seed: int | None = None,
    ) -> MovieRecord | None:
        """Pick a random well-reviewed movie matching optional filters."""
        pool = [
            m
            for m in self.movies
            if m.vote_count >= min_votes and self._passes_filters(m, genres, min_rating, year_range)
        ]
        if not pool:
            pool = [m for m in self.movies if self._passes_filters(m, genres, 0.0, year_range)]
        if not pool:
            return None
        rng = random.Random(seed)
        return rng.choice(pool)


def _record_from_dict(raw: dict[str, Any]) -> MovieRecord:
    """Convert a JSON catalog record dictionary into a typed MovieRecord."""
    raw_year = raw.get("year")
    raw_runtime = raw.get("runtime")
    return MovieRecord(
        movie_id=int(raw["movie_id"]),
        title=str(raw["title"]),
        display_title=str(raw.get("display_title") or raw["title"]),
        year=int(raw_year) if raw_year is not None else None,
        genres=tuple(str(x) for x in raw.get("genres", ())),
        keywords=tuple(str(x) for x in raw.get("keywords", ())),
        cast=tuple(str(x) for x in raw.get("cast", ())),
        directors=tuple(str(x) for x in raw.get("directors", ())),
        overview=str(raw.get("overview") or ""),
        tagline=str(raw.get("tagline") or ""),
        runtime=int(raw_runtime) if raw_runtime is not None else None,
        vote_average=float(raw.get("vote_average") or 0.0),
        vote_count=int(raw.get("vote_count") or 0),
        weighted_rating=float(raw.get("weighted_rating") or raw.get("vote_average") or 0.0),
        quality_score=float(raw.get("quality_score") or 0.5),
        popularity=float(raw.get("popularity") or 0.0),
        original_language=str(raw.get("original_language") or ""),
    )


def _load_legacy_catalog(
    legacy_movies_path: Path,
    legacy_sim_path: Path,
) -> MovieCatalog:
    """Load legacy movies_dict.pkl + similarity.pkl when compact artifacts are unavailable."""
    import pandas as pd

    with legacy_movies_path.open("rb") as fh:
        raw_dict = pickle.load(fh)
    df = pd.DataFrame(raw_dict)
    with legacy_sim_path.open("rb") as fh:
        sim_matrix = np.asarray(pickle.load(fh), dtype=np.float32)

    movies: list[MovieRecord] = []
    seen_display: set[str] = set()
    for row in df.to_dict(orient="records"):
        movie_id = int(row["movie_id"])
        title = str(row["title"])
        display = title if title not in seen_display else f"{title} [{movie_id}]"
        seen_display.add(display)
        movies.append(
            MovieRecord(
                movie_id=movie_id,
                title=title,
                display_title=display,
                year=None,
                genres=(),
                keywords=(),
                cast=(),
                directors=(),
                overview="",
                tagline="",
                runtime=None,
                vote_average=0.0,
                vote_count=0,
                weighted_rating=0.0,
                quality_score=0.5,
                popularity=0.0,
                original_language="",
            )
        )

    dummy_indices = np.zeros((len(movies), 1), dtype=np.uint16)
    return MovieCatalog(
        movies=movies,
        indices=dummy_indices,
        scores=sim_matrix,
        is_full_matrix=True,
    )


def load_catalog(
    artifacts_dir: Path = DEFAULT_ARTIFACTS_DIR,
    legacy_movies_path: Path = Path("movies_dict.pkl"),
    legacy_sim_path: Path = Path("similarity.pkl"),
) -> MovieCatalog:
    """Load compact precomputed artifacts, falling back to legacy pickle files if needed."""
    catalog_path = artifacts_dir / DEFAULT_CATALOG_FILE
    sim_path = artifacts_dir / DEFAULT_SIMILARITY_FILE

    if catalog_path.exists() and sim_path.exists():
        with gzip.open(catalog_path, "rt", encoding="utf-8") as fh:
            raw_records: list[dict[str, Any]] = json.load(fh)
        movies = [_record_from_dict(item) for item in raw_records]
        with np.load(sim_path) as archive:
            indices = archive["indices"]
            scores = archive["scores"]
        return MovieCatalog(
            movies=movies,
            indices=indices,
            scores=scores,
            is_full_matrix=False,
        )

    if legacy_movies_path.exists() and legacy_sim_path.exists():
        return _load_legacy_catalog(legacy_movies_path, legacy_sim_path)

    raise FileNotFoundError(
        f"No recommendation artifacts found in '{artifacts_dir}' "
        "and no legacy pickle files present. Run `python build_model.py` first."
    )

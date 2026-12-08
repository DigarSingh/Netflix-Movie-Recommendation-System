"""Tests for the core recommendation, search, filtering, and discovery engine."""

from __future__ import annotations

import pickle
from pathlib import Path

import numpy as np
import pytest

from recommender import load_catalog


def test_real_artifacts_catalog_integrity() -> None:
    catalog = load_catalog()
    assert len(catalog) == 4803
    assert len(set(catalog.display_titles)) == 4803
    assert "Science Fiction" in catalog.all_genres
    min_y, max_y = catalog.year_bounds
    assert 1900 <= min_y < max_y <= 2020


def test_recommend_excludes_source_and_explains_matches() -> None:
    catalog = load_catalog()
    result = catalog.recommend("Iron Man", top_n=5)
    assert result is not None
    assert result.source.title == "Iron Man"
    assert len(result.recommendations) == 5

    rec_ids = [r.movie.movie_id for r in result.recommendations]
    assert result.source.movie_id not in rec_ids
    assert any("Iron Man" in r.movie.title for r in result.recommendations)
    assert all(0 <= r.match_percent <= 99 for r in result.recommendations)
    assert any(r.shared_genres for r in result.recommendations)


def test_duplicate_title_disambiguation_and_fuzzy_lookup() -> None:
    catalog = load_catalog()

    res_1989 = catalog.recommend("Batman (1989)", top_n=3)
    res_1966 = catalog.recommend("Batman (1966)", top_n=3)
    assert res_1989 is not None
    assert res_1966 is not None
    assert res_1989.source.movie_id != res_1966.source.movie_id
    assert res_1989.source.year == 1989
    assert res_1966.source.year == 1966

    fuzzy_hits = catalog.search_movies("incepton", limit=3)
    assert fuzzy_hits
    assert fuzzy_hits[0].movie.title == "Inception"

    fuzzy_rec = catalog.recommend("incepton", top_n=5, allow_fuzzy=True)
    assert fuzzy_rec is not None
    assert fuzzy_rec.source.title == "Inception"

    assert catalog.recommend("incepton", allow_fuzzy=False) is None


def test_recommend_filters_and_validation() -> None:
    catalog = load_catalog()
    res = catalog.recommend(
        "Toy Story",
        top_n=10,
        genres=["Animation"],
        min_rating=7.0,
        year_range=(1995, 2015),
    )
    assert res is not None
    assert len(res.recommendations) > 0
    for rec in res.recommendations:
        assert "Animation" in rec.movie.genres
        assert rec.movie.vote_average >= 7.0
        assert rec.movie.year is not None and 1995 <= rec.movie.year <= 2015

    with pytest.raises(ValueError, match="top_n"):
        catalog.recommend("Avatar", top_n=0)


def test_browse_and_random_movie() -> None:
    catalog = load_catalog()
    top_rated = catalog.browse_movies(genres=["Science Fiction"], sort_by="rating", limit=5)
    assert len(top_rated) == 5
    assert all("Science Fiction" in m.genres for m in top_rated)
    assert top_rated == sorted(
        top_rated,
        key=lambda m: (m.weighted_rating, m.vote_count),
        reverse=True,
    )

    pick_a = catalog.random_movie(genres=["Drama"], min_rating=7.0, seed=42)
    pick_b = catalog.random_movie(genres=["Drama"], min_rating=7.0, seed=42)
    assert pick_a is not None
    assert pick_a == pick_b

    impossible = catalog.random_movie(year_range=(1800, 1850))
    assert impossible is None


def test_legacy_pickle_fallback_and_missing_error(tmp_path: Path) -> None:
    missing_dir = tmp_path / "missing_artifacts"
    with pytest.raises(FileNotFoundError, match="build_model.py"):
        load_catalog(
            artifacts_dir=missing_dir,
            legacy_movies_path=tmp_path / "no_movies.pkl",
            legacy_sim_path=tmp_path / "no_sim.pkl",
        )

    movies_pkl = tmp_path / "movies_dict.pkl"
    sim_pkl = tmp_path / "similarity.pkl"
    with movies_pkl.open("wb") as fh:
        pickle.dump(
            {
                "movie_id": {0: 1, 1: 2, 2: 3},
                "title": {0: "Alpha", 1: "Beta", 2: "Gamma"},
                "tags": {0: "a", 1: "b", 2: "c"},
            },
            fh,
        )
    sim = np.array(
        [
            [1.0, 0.9, 0.2],
            [0.9, 1.0, 0.3],
            [0.2, 0.3, 1.0],
        ],
        dtype=np.float32,
    )
    with sim_pkl.open("wb") as fh:
        pickle.dump(sim, fh)

    legacy = load_catalog(
        artifacts_dir=missing_dir,
        legacy_movies_path=movies_pkl,
        legacy_sim_path=sim_pkl,
    )
    assert legacy.is_full_matrix is True
    res = legacy.recommend("Alpha", top_n=2, quality_weight=0.0)
    assert res is not None
    assert [r.movie.title for r in res.recommendations] == ["Beta", "Gamma"]

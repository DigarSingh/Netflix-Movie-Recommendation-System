"""Tests for the offline model and catalog build pipeline."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from build_model import (
    build_artifacts,
    compute_topk_similarity,
    load_and_prepare_catalog,
)
from recommender import load_catalog


def _write_synthetic_tmdb(tmp_path: Path) -> tuple[Path, Path]:
    movies_rows = [
        {
            "id": 100,
            "title": "Space Hero",
            "original_title": "Space Hero",
            "genres": '[{"id": 28, "name": "Action"}, {"id": 878, "name": "Science Fiction"}]',
            "keywords": '[{"id": 1, "name": "space travel"}, {"id": 2, "name": "alien"}]',
            "overview": "A lone astronaut journeys across the galaxy to save Earth.",
            "tagline": "Beyond the stars.",
            "release_date": "2010-07-16",
            "runtime": 140,
            "vote_average": 8.4,
            "vote_count": 5000,
            "popularity": 95.0,
            "original_language": "en",
        },
        {
            "id": 101,
            "title": "Galaxy Quest Two",
            "original_title": "Galaxy Quest Two",
            "genres": '[{"id": 878, "name": "Science Fiction"}, {"id": 12, "name": "Adventure"}]',
            "keywords": '[{"id": 1, "name": "space travel"}, {"id": 3, "name": "spaceship"}]',
            "overview": "Astronaut crew travels across space on a perilous mission.",
            "tagline": "Into orbit.",
            "release_date": "2014-11-05",
            "runtime": 128,
            "vote_average": 7.9,
            "vote_count": 3200,
            "popularity": 80.0,
            "original_language": "en",
        },
        {
            "id": 268,
            "title": "Batman",
            "original_title": "Batman",
            "genres": '[{"id": 28, "name": "Action"}, {"id": 14, "name": "Fantasy"}]',
            "keywords": '[{"id": 4, "name": "superhero"}]',
            "overview": "The Dark Knight defends Gotham City from the Joker.",
            "tagline": "Justice in the shadows.",
            "release_date": "1989-06-23",
            "runtime": 126,
            "vote_average": 7.0,
            "vote_count": 2100,
            "popularity": 45.0,
            "original_language": "en",
        },
        {
            "id": 2661,
            "title": "Batman",
            "original_title": "Batman",
            "genres": '[{"id": 35, "name": "Comedy"}, {"id": 28, "name": "Action"}]',
            "keywords": '[{"id": 4, "name": "superhero"}]',
            "overview": None,
            "tagline": None,
            "release_date": "1966-07-30",
            "runtime": None,
            "vote_average": 6.1,
            "vote_count": 203,
            "popularity": 10.0,
            "original_language": "en",
        },
        {
            "id": 999,
            "title": "Mystery Zero",
            "original_title": "Mystery Zero",
            "genres": "bad-json",
            "keywords": "[]",
            "overview": None,
            "tagline": None,
            "release_date": None,
            "runtime": None,
            "vote_average": 5.5,
            "vote_count": 12,
            "popularity": 2.0,
            "original_language": "en",
        },
    ]
    credits_rows = [
        {
            "movie_id": 100,
            "title": "Space Hero",
            "cast": '[{"name": "Jane Doe"}, {"name": "John Smith"}]',
            "crew": '[{"job": "Director", "name": "Chris Nolan"}]',
        },
        {
            "movie_id": 101,
            "title": "Galaxy Quest Two",
            "cast": '[{"name": "Jane Doe"}]',
            "crew": '[{"job": "Director", "name": "Chris Nolan"}]',
        },
        {
            "movie_id": 268,
            "title": "Batman",
            "cast": '[{"name": "Michael Keaton"}]',
            "crew": '[{"job": "Director", "name": "Tim Burton"}]',
        },
        {
            "movie_id": 2661,
            "title": "Batman",
            "cast": '[{"name": "Adam West"}]',
            "crew": '[{"job": "Director", "name": "Leslie Martinson"}]',
        },
        {
            "movie_id": 999,
            "title": "Mystery Zero",
            "cast": "[]",
            "crew": "not-valid-json",
        },
    ]

    movies_path = tmp_path / "movies.xls"
    credits_path = tmp_path / "credits.xls"
    pd.DataFrame(movies_rows).to_csv(movies_path, index=False)
    pd.DataFrame(credits_rows).to_csv(credits_path, index=False)
    return movies_path, credits_path


def test_load_and_prepare_catalog_handles_duplicates_and_nulls(tmp_path: Path) -> None:
    movies_path, credits_path = _write_synthetic_tmdb(tmp_path)
    records = load_and_prepare_catalog(movies_path, credits_path)

    assert len(records) == 5
    display_titles = [r["display_title"] for r in records]
    assert len(set(display_titles)) == 5
    assert "Batman (1989)" in display_titles
    assert "Batman (1966)" in display_titles

    mystery = next(r for r in records if r["movie_id"] == 999)
    assert mystery["year"] is None
    assert mystery["runtime"] is None
    assert mystery["genres"] == []
    assert mystery["directors"] == []
    assert mystery["overview"] == ""


def test_build_artifacts_and_roundtrip_load(tmp_path: Path) -> None:
    movies_path, credits_path = _write_synthetic_tmdb(tmp_path)
    out_dir = tmp_path / "artifacts"
    cat_path, sim_path = build_artifacts(
        movies_path=movies_path,
        credits_path=credits_path,
        output_dir=out_dir,
        top_k=3,
    )

    assert cat_path.exists()
    assert sim_path.exists()

    catalog = load_catalog(artifacts_dir=out_dir)
    assert len(catalog) == 5
    assert catalog.indices.shape == (5, 3)
    assert catalog.scores.shape == (5, 3)

    res = catalog.recommend(100, top_n=2, quality_weight=0.0)
    assert res is not None
    assert res.source.movie_id == 100
    assert res.recommendations[0].movie.movie_id == 101
    assert res.recommendations[0].shared_directors == ("Chris Nolan",)


def test_compute_topk_similarity_requires_at_least_two_movies() -> None:
    with pytest.raises(ValueError, match="at least 2"):
        compute_topk_similarity(
            [
                {
                    "movie_id": 1,
                    "title": "Solo",
                    "genres": [],
                    "directors": [],
                    "cast": [],
                    "keywords": [],
                    "tagline": "",
                    "overview": "Only one movie",
                }
            ]
        )

    with pytest.raises(ValueError, match="top_k"):
        compute_topk_similarity(
            [
                {
                    "movie_id": 1,
                    "title": "A",
                    "genres": ["Drama"],
                    "directors": [],
                    "cast": [],
                    "keywords": [],
                    "tagline": "",
                    "overview": "First",
                },
                {
                    "movie_id": 2,
                    "title": "B",
                    "genres": ["Drama"],
                    "directors": [],
                    "cast": [],
                    "keywords": [],
                    "tagline": "",
                    "overview": "Second",
                },
            ],
            top_k=0,
        )
    assert np.isfinite(np.float16(0.5))

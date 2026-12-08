"""Tests for poster, rating, and trailer enrichment client."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import requests

from posters import (
    build_placeholder_poster,
    fetch_enrichments_batch,
    fetch_movie_enrichment,
)


def test_placeholder_poster_escapes_xml_and_starts_with_svg_data_uri() -> None:
    uri = build_placeholder_poster("Batman & Robin <Test>", year=1997)
    assert uri.startswith("data:image/svg+xml;utf8,")
    assert "1997" in uri
    assert "%26amp%3B" in uri
    assert "%26lt%3B" in uri


def test_fetch_movie_enrichment_offline_fallback() -> None:
    enrichment = fetch_movie_enrichment(27205, "Inception", 2010)
    assert enrichment.is_fallback_poster is True
    assert enrichment.poster_url.startswith("data:image/svg+xml;utf8,")
    assert enrichment.tmdb_url == "https://www.themoviedb.org/movie/27205"
    assert "Inception+2010+official+trailer" in enrichment.trailer_url
    assert enrichment.imdb_url is None


def test_fetch_movie_enrichment_omdb_year_fallback_and_https_upgrade() -> None:
    resp_miss = MagicMock()
    resp_miss.raise_for_status.return_value = None
    resp_miss.json.return_value = {"Response": "False", "Error": "Movie not found!"}

    resp_hit = MagicMock()
    resp_hit.raise_for_status.return_value = None
    resp_hit.json.return_value = {
        "Response": "True",
        "Poster": "http://img.example.com/poster.jpg",
        "imdbRating": "8.8",
        "imdbID": "tt1375666",
        "Rated": "PG-13",
        "Awards": "Won 4 Oscars.",
    }

    with patch("posters.requests.get", side_effect=[resp_miss, resp_hit]) as mock_get:
        enrichment = fetch_movie_enrichment(
            27205,
            "Inception",
            2010,
            omdb_api_key="test-key",
        )

    assert mock_get.call_count == 2
    assert enrichment.is_fallback_poster is False
    assert enrichment.poster_url == "https://img.example.com/poster.jpg"
    assert enrichment.imdb_rating == "8.8"
    assert enrichment.imdb_url == "https://www.imdb.com/title/tt1375666/"
    assert enrichment.rated == "PG-13"
    assert enrichment.awards == "Won 4 Oscars."


def test_fetch_movie_enrichment_tmdb_trailer_and_network_resilience() -> None:
    tmdb_resp = MagicMock()
    tmdb_resp.raise_for_status.return_value = None
    tmdb_resp.json.return_value = {
        "poster_path": "/abc123.jpg",
        "imdb_id": "tt0468569",
        "videos": {
            "results": [
                {"site": "YouTube", "type": "Trailer", "key": "EXeTwQWrcwY"},
            ]
        },
    }

    with patch("posters.requests.get", return_value=tmdb_resp):
        enrichment = fetch_movie_enrichment(
            155,
            "The Dark Knight",
            2008,
            tmdb_api_key="tmdb-key",
        )

    assert enrichment.is_fallback_poster is False
    assert enrichment.poster_url == "https://image.tmdb.org/t/p/w500/abc123.jpg"
    assert enrichment.trailer_url == "https://www.youtube.com/watch?v=EXeTwQWrcwY"
    assert enrichment.imdb_url == "https://www.imdb.com/title/tt0468569/"

    with patch("posters.requests.get", side_effect=requests.Timeout("timed out")):
        broken = fetch_movie_enrichment(155, "The Dark Knight", 2008, omdb_api_key="k")
    assert broken.is_fallback_poster is True
    assert broken.poster_url.startswith("data:image/svg+xml;utf8,")


def test_fetch_enrichments_batch_returns_all_movies() -> None:
    movies = [
        (19995, "Avatar", 2009),
        (27205, "Inception", 2010),
        (155, "The Dark Knight", 2008),
    ]
    res = fetch_enrichments_batch(movies)
    assert set(res.keys()) == {19995, 27205, 155}
    assert all(item.is_fallback_poster for item in res.values())

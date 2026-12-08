"""End-to-end Streamlit UI tests via AppTest (offline, deterministic)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import streamlit as st
from streamlit.testing.v1 import AppTest

from posters import MovieEnrichment, build_placeholder_poster

APP_PATH = str(Path(__file__).resolve().parent.parent / "app.py")


def _fake_batch(
    movies: list[tuple[int, str, int | None]],
    omdb_api_key: str = "",
    tmdb_api_key: str = "",
    max_workers: int = 5,
    timeout: float = 5.0,
) -> dict[int, MovieEnrichment]:
    _ = (omdb_api_key, tmdb_api_key, max_workers, timeout)
    return {
        mid: MovieEnrichment(
            poster_url=build_placeholder_poster(title, year),
            imdb_rating=None,
            imdb_id=None,
            rated=None,
            awards=None,
            trailer_url=f"https://www.youtube.com/results?search_query={title}",
            tmdb_url=f"https://www.themoviedb.org/movie/{mid}",
            imdb_url=None,
            is_fallback_poster=True,
        )
        for mid, title, year in movies
    }


def test_app_browse_quick_pick_recommend_and_watchlist() -> None:
    st.cache_data.clear()
    with patch("posters.fetch_enrichments_batch", side_effect=_fake_batch):
        at = AppTest.from_file(APP_PATH, default_timeout=20)
        at.run()
        assert not at.exception

        # Center search uses text_input rather than a dropdown selectbox.
        assert any(ti.key == "search_query_text" for ti in at.text_input)

        # Click quick-pick Inception button.
        inception_btn = next(btn for btn in at.button if btn.label == "Inception")
        inception_btn.click().run()
        assert not at.exception
        assert at.session_state["selected_movie_id"] == 27205

        # Add Inception to watchlist from spotlight button.
        wl_btn = next(btn for btn in at.button if btn.label == "Add to watchlist")
        wl_btn.click().run()
        assert not at.exception
        assert 27205 in at.session_state["watchlist"]

        # Pivot via "More like this" on the first recommended card.
        more_btn = next(btn for btn in at.button if btn.label == "More like this")
        more_btn.click().run()
        assert not at.exception
        assert at.session_state["selected_movie_id"] != 27205

        # Trigger Surprise me and then return to Browse view.
        surprise_btn = next(btn for btn in at.button if btn.label == "Surprise me")
        surprise_btn.click().run()
        assert not at.exception
        assert at.session_state["selected_movie_id"] is not None

        browse_btn = next(btn for btn in at.button if btn.label == "Back to browse")
        browse_btn.click().run()
        assert not at.exception
        assert at.session_state["selected_movie_id"] is None


def test_app_center_text_search_fuzzy_and_disambiguation() -> None:
    st.cache_data.clear()
    with patch("posters.fetch_enrichments_batch", side_effect=_fake_batch):
        at = AppTest.from_file(APP_PATH, default_timeout=20)
        at.run()
        assert not at.exception

        # Typo query resolves via center search form without dropdown.
        search_input = next(ti for ti in at.text_input if ti.key == "search_query_text")
        search_input.set_value("incepton")
        search_btn = next(btn for btn in at.button if btn.label == "Search")
        search_btn.click().run()
        assert not at.exception
        assert at.session_state["selected_movie_id"] == 27205

        # Ambiguous query ("batman") offers inline disambiguation alternatives.
        search_input = next(ti for ti in at.text_input if ti.key == "search_query_text")
        search_input.set_value("batman")
        search_btn = next(btn for btn in at.button if btn.label == "Search")
        search_btn.click().run()
        assert not at.exception
        assert len(at.session_state["search_alternatives"]) > 0

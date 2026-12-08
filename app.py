"""Streamlit web application for the Netflix Movie Recommender System."""

from __future__ import annotations

import csv
import html
import io
import os
from pathlib import Path
from typing import Literal

import streamlit as st

from posters import (
    MovieEnrichment,
    fetch_enrichments_batch,
)
from recommender import (
    MovieCatalog,
    MovieRecord,
    Recommendation,
    load_catalog,
)

st.set_page_config(
    page_title="Netflix Movie Recommender",
    page_icon="N",
    layout="wide",
)

QUICK_PICKS = (
    "Inception (2010)",
    "The Dark Knight (2008)",
    "Interstellar (2014)",
    "Avatar (2009)",
    "Toy Story (1995)",
    "The Godfather (1972)",
)

STAR_SVG = (
    "<svg width='12' height='12' viewBox='0 0 24 24' fill='#d9a441' "
    "style='vertical-align:-1px;margin-right:3px;' aria-hidden='true'>"
    "<path d='M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 "
    "3.25L7 14.14 2 9.27l6.91-1.01L12 2z'/></svg>"
)


def _read_secret_or_env(key: str) -> str:
    """Resolve configuration from Streamlit secrets or environment variables."""
    try:
        secret_val = st.secrets.get(key, "")
        if secret_val:
            return str(secret_val).strip()
    except Exception:
        pass
    return os.getenv(key, "").strip()


def _load_css() -> None:
    css_path = Path(__file__).parent / "styles.css"
    if css_path.exists():
        css = css_path.read_text(encoding="utf-8")
        st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


@st.cache_resource
def _get_catalog() -> MovieCatalog:
    return load_catalog()


@st.cache_data(ttl=3600, show_spinner=False)
def _cached_enrichments(
    movie_keys: tuple[tuple[int, str, int | None], ...],
    has_omdb_key: bool,
    has_tmdb_key: bool,
    _omdb_api_key: str,
    _tmdb_api_key: str,
) -> dict[int, MovieEnrichment]:
    # Unused flags ensure Streamlit cache distinguishes key presence without storing raw secrets.
    _ = (has_omdb_key, has_tmdb_key)
    return fetch_enrichments_batch(
        list(movie_keys),
        omdb_api_key=_omdb_api_key,
        tmdb_api_key=_tmdb_api_key,
    )


def _init_session_state() -> None:
    if "selected_movie_id" not in st.session_state:
        st.session_state["selected_movie_id"] = None
    if "watchlist" not in st.session_state:
        st.session_state["watchlist"] = []
    if "search_alternatives" not in st.session_state:
        st.session_state["search_alternatives"] = []
    if "search_error" not in st.session_state:
        st.session_state["search_error"] = ""
    if "search_query_text" not in st.session_state:
        st.session_state["search_query_text"] = ""


def _select_movie(movie_id: int | None, clear_alternatives: bool = True) -> None:
    st.session_state["selected_movie_id"] = movie_id
    st.session_state["search_error"] = ""
    if clear_alternatives:
        st.session_state["search_alternatives"] = []


def _toggle_watchlist(movie_id: int) -> None:
    watchlist: list[int] = list(st.session_state.get("watchlist", []))
    if movie_id in watchlist:
        watchlist.remove(movie_id)
    else:
        watchlist.append(movie_id)
    st.session_state["watchlist"] = watchlist


def _clear_watchlist() -> None:
    st.session_state["watchlist"] = []


def _run_search(catalog: MovieCatalog, raw_query: str) -> None:
    query = raw_query.strip()
    if not query:
        st.session_state["selected_movie_id"] = None
        st.session_state["search_alternatives"] = []
        st.session_state["search_error"] = ""
        return

    matches = catalog.search_movies(query, limit=5)
    if not matches:
        st.session_state["search_alternatives"] = []
        st.session_state["search_error"] = (
            f'No movie found matching "{query}". Check the spelling or pick a film below.'
        )
        return

    st.session_state["selected_movie_id"] = matches[0].movie.movie_id
    st.session_state["search_alternatives"] = [m.movie.movie_id for m in matches[1:5]]
    st.session_state["search_error"] = ""


def _surprise_me(
    catalog: MovieCatalog,
    genres: list[str] | None,
    min_rating: float,
    year_range: tuple[int, int],
) -> None:
    pick = catalog.random_movie(
        genres=genres or None,
        min_rating=max(6.0, min_rating),
        year_range=year_range,
    )
    if pick is not None:
        _select_movie(pick.movie_id, clear_alternatives=True)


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


def _watchlist_csv(movies: list[MovieRecord]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["movie_id", "title", "year", "genres", "vote_average", "directors"])
    for m in movies:
        writer.writerow(
            [
                m.movie_id,
                m.title,
                m.year or "",
                "; ".join(m.genres),
                m.vote_average,
                "; ".join(m.directors),
            ]
        )
    return buf.getvalue()


def _poster_html(movie: MovieRecord, enrichment: MovieEnrichment | None) -> str:
    year_txt = str(movie.year) if movie.year is not None else "Film"
    safe_title = html.escape(movie.title)
    fallback_layer = (
        "<div class='poster-fallback'>"
        f"<div class='poster-fallback-year'>{html.escape(year_txt)}</div>"
        f"<div class='poster-fallback-title'>{safe_title}</div>"
        "<div class='poster-fallback-foot'>TMDB</div>"
        "</div>"
    )
    img_layer = ""
    if enrichment is not None and not enrichment.is_fallback_poster and enrichment.poster_url:
        safe_src = html.escape(enrichment.poster_url, quote=True)
        safe_alt = html.escape(f"{movie.display_title} poster", quote=True)
        img_layer = (
            f"<img src='{safe_src}' alt='{safe_alt}' loading='lazy' referrerpolicy='no-referrer'/>"
        )
    return f"<div class='poster-frame'>{fallback_layer}{img_layer}</div>"


def _render_spotlight(
    movie: MovieRecord,
    enrichment: MovieEnrichment | None,
    in_watchlist: bool,
) -> None:
    col_poster, col_info = st.columns([1, 3.2], gap="large")
    with col_poster:
        st.markdown(_poster_html(movie, enrichment), unsafe_allow_html=True)

    with col_info:
        meta_items: list[str] = []
        if movie.year is not None:
            meta_items.append(f"<span>{movie.year}</span>")
        if movie.runtime:
            meta_items.append(f"<span>{movie.runtime} min</span>")
        if enrichment and enrichment.rated:
            meta_items.append(f"<span>{html.escape(enrichment.rated)}</span>")
        if movie.vote_average > 0:
            meta_items.append(
                f"<span class='rating-text'>{STAR_SVG}{movie.vote_average:.1f} TMDB"
                f" ({movie.vote_count:,})</span>"
            )
        if enrichment and enrichment.imdb_rating:
            imdb_txt = html.escape(enrichment.imdb_rating)
            meta_items.append(f"<span class='rating-text'>{imdb_txt} IMDb</span>")

        genre_chips = "".join(
            f"<span class='genre-chip'>{html.escape(g)}</span>" for g in movie.genres[:4]
        )

        tagline_html = (
            f"<div class='spotlight-tagline'>“{html.escape(movie.tagline)}”</div>"
            if movie.tagline
            else ""
        )
        overview_text = (
            html.escape(movie.overview)
            if movie.overview
            else "No overview available in the dataset."
        )
        directors_text = html.escape(", ".join(movie.directors)) if movie.directors else "Unknown"
        cast_text = html.escape(", ".join(movie.cast[:5])) if movie.cast else "Not listed"
        awards_html = (
            f"<br/><strong>Awards:</strong> {html.escape(enrichment.awards)}"
            if enrichment and enrichment.awards
            else ""
        )

        links_html = ""
        if enrichment:
            link_items = [
                f"<a class='ext-link' href='{html.escape(enrichment.trailer_url, quote=True)}' "
                "target='_blank' rel='noopener noreferrer'>Watch trailer</a>",
                f"<a class='ext-link' href='{html.escape(enrichment.tmdb_url, quote=True)}' "
                "target='_blank' rel='noopener noreferrer'>TMDB</a>",
            ]
            if enrichment.imdb_url:
                link_items.append(
                    f"<a class='ext-link' href='{html.escape(enrichment.imdb_url, quote=True)}' "
                    "target='_blank' rel='noopener noreferrer'>IMDb</a>"
                )
            links_html = f"<div class='link-row'>{''.join(link_items)}</div>"

        st.markdown(
            f"""
            <div class='spotlight-panel'>
                <div class='spotlight-title'>{html.escape(movie.title)}</div>
                {tagline_html}
                <div class='spotlight-meta'>
                    {" · ".join(meta_items)}
                    {genre_chips}
                </div>
                <div class='spotlight-overview'>{overview_text}</div>
                <div class='spotlight-credits'>
                    <strong>Director:</strong> {directors_text}<br/>
                    <strong>Cast:</strong> {cast_text}
                    {awards_html}
                </div>
                {links_html}
            </div>
            """,
            unsafe_allow_html=True,
        )

        btn_col1, btn_col2, _ = st.columns([1.4, 1.2, 2.6], gap="small")
        with btn_col1:
            wl_label = "Saved in watchlist" if in_watchlist else "Add to watchlist"
            st.button(
                wl_label,
                key=f"spotlight_wl_{movie.movie_id}",
                on_click=_toggle_watchlist,
                args=(movie.movie_id,),
                use_container_width=True,
            )
        with btn_col2:
            st.button(
                "Back to browse",
                key="clear_selection_btn",
                on_click=_select_movie,
                args=(None, True),
                use_container_width=True,
            )


def _render_movie_card(
    movie: MovieRecord,
    enrichment: MovieEnrichment | None,
    in_watchlist: bool,
    key_prefix: str,
    fit_percent: int | None = None,
    reason_text: str | None = None,
    primary_action_label: str = "More like this",
) -> None:
    st.markdown(_poster_html(movie, enrichment), unsafe_allow_html=True)

    metric_parts: list[str] = []
    if fit_percent is not None:
        metric_parts.append(f"<span class='metric-match'>{fit_percent}% match</span>")
    if movie.vote_average > 0:
        metric_parts.append(f"<span class='metric-score'>{STAR_SVG}{movie.vote_average:.1f}</span>")
    if enrichment and enrichment.imdb_rating:
        metric_parts.append(f"<span>IMDb {html.escape(enrichment.imdb_rating)}</span>")

    genres_line = ", ".join(movie.genres[:2]) if movie.genres else "Film"
    year_part = f"{movie.year} · " if movie.year is not None else ""

    if reason_text:
        reason_line = html.escape(reason_text)
    elif movie.directors:
        reason_line = f"Dir: {html.escape(', '.join(movie.directors[:1]))}"
    else:
        reason_line = "TMDB catalog"

    safe_display = html.escape(movie.display_title, quote=True)
    safe_title = html.escape(movie.title)
    st.markdown(
        f"""
        <div class='movie-card-body'>
            <div class='movie-card-title' title='{safe_display}'>{safe_title}</div>
            <div class='movie-card-sub'>{html.escape(year_part + genres_line)}</div>
            <div class='movie-card-metrics'>{" · ".join(metric_parts) or "&nbsp;"}</div>
            <div class='movie-card-reason' title='{reason_line}'>{reason_line}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    c1, c2 = st.columns([2.15, 1.35], gap="small")
    with c1:
        st.button(
            primary_action_label,
            key=f"{key_prefix}_pick_{movie.movie_id}",
            on_click=_select_movie,
            args=(movie.movie_id, True),
            type="primary",
            use_container_width=True,
        )
    with c2:
        st.button(
            "Saved" if in_watchlist else "Save",
            key=f"{key_prefix}_wl_{movie.movie_id}",
            on_click=_toggle_watchlist,
            args=(movie.movie_id,),
            use_container_width=True,
        )


def main() -> None:
    """Render the Streamlit Movie Recommender application."""
    _load_css()
    _init_session_state()

    try:
        catalog = _get_catalog()
    except FileNotFoundError as exc:
        st.error(str(exc))
        st.stop()

    omdb_key = _read_secret_or_env("OMDB_API_KEY")
    tmdb_key = _read_secret_or_env("TMDB_API_KEY")
    min_year, max_year = catalog.year_bounds

    # Sidebar: Tuning, Filters, and Watchlist
    with st.sidebar:
        st.markdown("### Tuning")
        top_n = st.slider("Number of picks", min_value=5, max_value=15, value=5, step=5)
        quality_weight = st.slider(
            "Quality boost",
            min_value=0.0,
            max_value=0.35,
            value=0.15,
            step=0.05,
            help="0.0 uses pure content similarity; higher values favor better-rated films.",
        )

        st.divider()
        st.markdown("### Filters")
        selected_genres = st.multiselect(
            "Genres",
            options=catalog.all_genres,
            placeholder="All genres",
        )
        selected_years = st.slider(
            "Release years",
            min_value=min_year,
            max_value=max_year,
            value=(min_year, max_year),
        )
        min_rating = st.slider(
            "Minimum TMDB rating",
            min_value=0.0,
            max_value=9.0,
            value=0.0,
            step=0.5,
        )

        st.divider()
        watchlist_ids: list[int] = list(st.session_state.get("watchlist", []))
        watchlist_movies = [m for mid in watchlist_ids if (m := catalog.get_by_id(mid)) is not None]
        st.markdown(f"### Watchlist ({len(watchlist_movies)})")
        if watchlist_movies:
            for item in watchlist_movies:
                w1, w2 = st.columns([4, 1], gap="small")
                with w1:
                    st.button(
                        item.display_title,
                        key=f"wl_go_{item.movie_id}",
                        on_click=_select_movie,
                        args=(item.movie_id, True),
                        use_container_width=True,
                    )
                with w2:
                    st.button(
                        "x",
                        key=f"wl_rm_{item.movie_id}",
                        on_click=_toggle_watchlist,
                        args=(item.movie_id,),
                        help="Remove from watchlist",
                        use_container_width=True,
                    )
            st.download_button(
                "Export CSV",
                data=_watchlist_csv(watchlist_movies),
                file_name="movie_watchlist.csv",
                mime="text/csv",
                use_container_width=True,
            )
            st.button(
                "Clear watchlist",
                on_click=_clear_watchlist,
                use_container_width=True,
            )
        else:
            st.caption("Save films from any card to build a watchlist.")

    # Header
    st.markdown(
        """
        <div class="hero">
            <h1>Netflix Movie Recommender</h1>
            <p>
                Search 4,803 films by title, explore similar picks,
                and filter by genre, year, or rating.
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Centered natural text search bar (no dropdown popup)
    _, center_col, _ = st.columns([0.55, 5.2, 0.55])
    with center_col:
        with st.form("movie_search_form", border=False):
            q_col, submit_col, surprise_col = st.columns([4.2, 1.15, 1.35], gap="small")
            with q_col:
                search_text = st.text_input(
                    "Search movies",
                    placeholder="Search a movie title (e.g., Inception, Batman, Toy Story)...",
                    key="search_query_text",
                    label_visibility="collapsed",
                )
            with submit_col:
                submitted = st.form_submit_button(
                    "Search",
                    type="primary",
                    use_container_width=True,
                )
            with surprise_col:
                surprised = st.form_submit_button(
                    "Surprise me",
                    use_container_width=True,
                )

        if surprised:
            _surprise_me(catalog, selected_genres, min_rating, selected_years)
        elif submitted:
            _run_search(catalog, search_text)

        search_error: str = st.session_state.get("search_error", "")
        if search_error:
            st.warning(search_error)

        alt_ids: list[int] = list(st.session_state.get("search_alternatives", []))
        alt_movies = [
            m
            for mid in alt_ids
            if (m := catalog.get_by_id(mid)) is not None
            and mid != st.session_state.get("selected_movie_id")
        ]
        if alt_movies:
            st.markdown(
                "<div class='quick-label'>Other close matches:</div>", unsafe_allow_html=True
            )
            alt_cols = st.columns(len(alt_movies), gap="small")
            for idx, alt in enumerate(alt_movies):
                with alt_cols[idx]:
                    st.button(
                        alt.display_title,
                        key=f"alt_{alt.movie_id}",
                        on_click=_select_movie,
                        args=(alt.movie_id, False),
                        use_container_width=True,
                    )

        # Quick picks sized to content length so titles never truncate
        quick_movies = [
            catalog.movies[ridx]
            for label in QUICK_PICKS
            if (ridx := catalog.resolve_index(label, allow_fuzzy=False)) is not None
        ]
        if quick_movies:
            col_weights = [max(4, len(m.title)) + 4 for m in quick_movies]
            quick_cols = st.columns(col_weights, gap="small")
            for idx, q_movie in enumerate(quick_movies):
                with quick_cols[idx]:
                    st.button(
                        q_movie.title,
                        key=f"quick_{q_movie.movie_id}",
                        on_click=_select_movie,
                        args=(q_movie.movie_id, True),
                        use_container_width=True,
                    )

    active_movie_id: int | None = st.session_state.get("selected_movie_id")
    active_movie = catalog.get_by_id(active_movie_id) if active_movie_id is not None else None
    watchlist_set = set(watchlist_ids)

    if active_movie is not None:
        result = catalog.recommend(
            active_movie.movie_id,
            top_n=top_n,
            genres=selected_genres or None,
            min_rating=min_rating,
            year_range=selected_years,
            quality_weight=quality_weight,
            allow_fuzzy=False,
        )
        recs = result.recommendations if result else []

        enrichment_keys = tuple(
            [(active_movie.movie_id, active_movie.title, active_movie.year)]
            + [(r.movie.movie_id, r.movie.title, r.movie.year) for r in recs]
        )
        with st.spinner("Loading movie details..."):
            enrichments = _cached_enrichments(
                enrichment_keys,
                bool(omdb_key),
                bool(tmdb_key),
                omdb_key,
                tmdb_key,
            )

        _render_spotlight(
            active_movie,
            enrichments.get(active_movie.movie_id),
            in_watchlist=active_movie.movie_id in watchlist_set,
        )

        sim_title = html.escape(active_movie.title)
        st.markdown(
            f"""
            <div class='section-header'>
                <div class='section-title'>Similar to {sim_title}</div>
                <div class='section-count'>{len(recs)} results</div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        if not recs:
            st.info(
                "No similar titles match your active sidebar filters. "
                "Try widening the year range, lowering minimum rating, or clearing genre filters."
            )
        else:
            if result and result.total_filtered_candidates < top_n:
                st.caption(
                    f"Showing {len(recs)} matching titles within the top neighbors "
                    "for your current filters."
                )
            max_content = max((r.content_score for r in recs), default=0.0)
            for row_start in range(0, len(recs), 5):
                rec_slice = recs[row_start : row_start + 5]
                row_cols = st.columns(5, gap="medium")
                for col_idx, rec in enumerate(rec_slice):
                    fit_pct = (
                        min(99, max(1, round((rec.content_score / max_content) * 98)))
                        if max_content > 0
                        else rec.match_percent
                    )
                    with row_cols[col_idx]:
                        _render_movie_card(
                            rec.movie,
                            enrichments.get(rec.movie.movie_id),
                            in_watchlist=rec.movie.movie_id in watchlist_set,
                            key_prefix=f"rec_{active_movie.movie_id}_{row_start + col_idx}",
                            fit_percent=fit_pct,
                            reason_text=_format_why(rec),
                            primary_action_label="More like this",
                        )
    else:
        hdr_col, sort_col = st.columns([3.8, 2.2], gap="medium", vertical_alignment="bottom")
        with sort_col:
            sort_choice = (
                st.segmented_control(
                    "Sort order",
                    options=["Popular", "Top Rated", "Newest"],
                    default="Popular",
                    label_visibility="collapsed",
                )
                or "Popular"
            )
        sort_map: dict[str, Literal["popularity", "rating", "year"]] = {
            "Popular": "popularity",
            "Top Rated": "rating",
            "Newest": "year",
        }
        browse_list = catalog.browse_movies(
            genres=selected_genres or None,
            min_rating=min_rating,
            year_range=selected_years,
            sort_by=sort_map[sort_choice],
            limit=10,
        )
        with hdr_col:
            st.markdown(
                f"""
                <div class='section-header section-header-plain'>
                    <div class='section-title'>Discover Movies · {html.escape(sort_choice)}</div>
                    <div class='section-count'>{len(browse_list)} titles</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        st.markdown(
            "<hr style='margin:0.55rem 0 1rem;border:none;border-top:1px solid var(--border);'/>",
            unsafe_allow_html=True,
        )

        if not browse_list:
            st.info("No films match your current sidebar filters.")
        else:
            browse_keys = tuple((m.movie_id, m.title, m.year) for m in browse_list)
            with st.spinner("Loading movie posters..."):
                enrichments = _cached_enrichments(
                    browse_keys,
                    bool(omdb_key),
                    bool(tmdb_key),
                    omdb_key,
                    tmdb_key,
                )
            for row_start in range(0, len(browse_list), 5):
                browse_slice = browse_list[row_start : row_start + 5]
                row_cols = st.columns(5, gap="medium")
                for col_idx, browse_movie in enumerate(browse_slice):
                    with row_cols[col_idx]:
                        _render_movie_card(
                            browse_movie,
                            enrichments.get(browse_movie.movie_id),
                            in_watchlist=browse_movie.movie_id in watchlist_set,
                            key_prefix=f"browse_{row_start + col_idx}",
                            primary_action_label="Find similar",
                        )

    st.markdown(
        """
        <div class="footer-bar">
            Made by Digar · Netflix Movie Recommender · TMDB 5000 Catalog
        </div>
        """,
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()

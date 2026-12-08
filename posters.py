"""Poster, rating, and trailer enrichment client with offline SVG fallback."""

from __future__ import annotations

import os
import re
import textwrap
import unicodedata
import urllib.parse
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import requests

OMDB_BASE_URL = "https://www.omdbapi.com/"
TMDB_API_BASE = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE = "https://image.tmdb.org/t/p/w500"
IMDB_SUGGEST_BASE = "https://v3.sg.media-imdb.com/suggestion"


@dataclass(frozen=True, slots=True)
class MovieEnrichment:
    """External poster, rating, and link metadata for a movie."""

    poster_url: str
    imdb_rating: str | None
    imdb_id: str | None
    rated: str | None
    awards: str | None
    trailer_url: str
    tmdb_url: str
    imdb_url: str | None
    is_fallback_poster: bool


def get_api_keys_from_env() -> tuple[str, str]:
    """Read optional OMDb and TMDB API keys from environment variables."""
    omdb_key = os.getenv("OMDB_API_KEY", "").strip()
    tmdb_key = os.getenv("TMDB_API_KEY", "").strip()
    return omdb_key, tmdb_key


def build_tmdb_url(movie_id: int) -> str:
    """Return the canonical TMDB movie page URL."""
    return f"https://www.themoviedb.org/movie/{movie_id}"


def build_youtube_search_url(title: str, year: int | None = None) -> str:
    """Return a fallback YouTube trailer search URL."""
    query = f"{title} {year} official trailer" if year else f"{title} official trailer"
    return f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}"


def _escape_xml(value: str) -> str:
    return (
        value.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&apos;")
    )


def build_placeholder_poster(title: str, year: int | None = None) -> str:
    """Generate a self-contained dark cinema SVG poster data URI as offline fallback."""
    wrapped = textwrap.wrap(title.strip() or "Movie", width=16)[:3]
    tspans = "".join(
        f'<tspan x="150" dy="{0 if i == 0 else 28}">{_escape_xml(line)}</tspan>'
        for i, line in enumerate(wrapped)
    )
    year_label = _escape_xml(str(year)) if year is not None else "TMDB PICK"
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 450">'
        "<defs>"
        '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0%" stop-color="#171e2b"/>'
        '<stop offset="100%" stop-color="#0a0e14"/>'
        "</linearGradient>"
        "</defs>"
        '<rect width="300" height="450" rx="16" fill="url(#bg)"/>'
        '<rect x="14" y="14" width="272" height="422" rx="12" fill="none" '
        'stroke="rgba(229,9,20,0.45)" stroke-width="2"/>'
        '<rect x="28" y="34" width="84" height="24" rx="12" fill="rgba(229,9,20,0.2)"/>'
        f'<text x="70" y="50" text-anchor="middle" fill="#ff9ca1" '
        'font-family="Arial,sans-serif" font-size="11" font-weight="bold" '
        f'letter-spacing="1.2">{year_label}</text>'
        f'<text x="150" y="210" text-anchor="middle" fill="#f2f4f8" '
        f'font-family="Arial,sans-serif" font-size="22" font-weight="bold">{tspans}</text>'
        '<text x="150" y="404" text-anchor="middle" fill="#9aa4b2" '
        'font-family="Arial,sans-serif" font-size="11" letter-spacing="2">NETFLIX DISCOVERY</text>'
        "</svg>"
    )
    return "data:image/svg+xml;utf8," + urllib.parse.quote(svg)


def _normalize_poster_url(raw_url: str | None) -> str | None:
    if not raw_url or raw_url == "N/A":
        return None
    cleaned = raw_url.strip()
    if cleaned.startswith("http://"):
        cleaned = "https://" + cleaned[len("http://") :]
    if cleaned.startswith("https://"):
        return cleaned
    return None


def _fetch_tmdb_details(
    movie_id: int,
    tmdb_api_key: str,
    timeout: float,
) -> dict[str, str | None]:
    result: dict[str, str | None] = {
        "poster_url": None,
        "imdb_id": None,
        "trailer_url": None,
    }
    if not tmdb_api_key:
        return result

    try:
        resp = requests.get(
            f"{TMDB_API_BASE}/movie/{movie_id}",
            params={
                "api_key": tmdb_api_key,
                "append_to_response": "videos,external_ids",
            },
            timeout=timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception:
        return result

    poster_path = payload.get("poster_path")
    if isinstance(poster_path, str) and poster_path.startswith("/"):
        result["poster_url"] = f"{TMDB_IMAGE_BASE}{poster_path}"

    imdb_id = payload.get("imdb_id") or (payload.get("external_ids") or {}).get("imdb_id")
    if isinstance(imdb_id, str) and imdb_id.strip():
        result["imdb_id"] = imdb_id.strip()

    videos = (payload.get("videos") or {}).get("results") or []
    for vid in videos:
        if (
            isinstance(vid, dict)
            and vid.get("site") == "YouTube"
            and vid.get("type") in {"Trailer", "Teaser"}
            and vid.get("key")
        ):
            result["trailer_url"] = f"https://www.youtube.com/watch?v={vid['key']}"
            break

    return result


def _fetch_omdb_details(
    title: str,
    year: int | None,
    omdb_api_key: str,
    timeout: float,
) -> dict[str, str | None]:
    empty: dict[str, str | None] = {
        "poster_url": None,
        "imdb_rating": None,
        "imdb_id": None,
        "rated": None,
        "awards": None,
    }
    if not omdb_api_key:
        return empty

    attempts: list[dict[str, str]] = []
    if year is not None:
        attempts.append({"t": title, "y": str(year), "apikey": omdb_api_key})
    attempts.append({"t": title, "apikey": omdb_api_key})

    for params in attempts:
        try:
            resp = requests.get(OMDB_BASE_URL, params=params, timeout=timeout)
            resp.raise_for_status()
            payload = resp.json()
        except Exception:
            continue

        if payload.get("Response") != "True":
            continue

        imdb_rating = payload.get("imdbRating")
        imdb_id = payload.get("imdbID")
        rated = payload.get("Rated")
        awards = payload.get("Awards")
        return {
            "poster_url": _normalize_poster_url(payload.get("Poster")),
            "imdb_rating": imdb_rating if imdb_rating and imdb_rating != "N/A" else None,
            "imdb_id": imdb_id if imdb_id and imdb_id != "N/A" else None,
            "rated": rated if rated and rated != "N/A" else None,
            "awards": awards if awards and awards != "N/A" else None,
        }

    return empty


def _imdb_slug(title: str) -> str:
    """Normalize a movie title into an ASCII underscore slug for IMDb suggestion lookup."""
    cleaned = title.replace("·", " ").replace("Æ", "Ae").replace("æ", "ae")
    ascii_text = unicodedata.normalize("NFKD", cleaned).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")


def _resize_imdb_poster(url: str) -> str:
    """Request a compact 380px poster thumbnail from IMDb/Amazon image CDN URLs."""
    if "._V1_." in url:
        return url.replace("._V1_.", "._V1_QL75_UX380_.")
    return url


def _fetch_imdb_suggestion_details(
    title: str,
    year: int | None,
    timeout: float,
) -> dict[str, str | None]:
    """Keyless fallback using IMDb's public autocomplete CDN for poster URL and IMDb ID."""
    empty: dict[str, str | None] = {"poster_url": None, "imdb_id": None}
    slug = _imdb_slug(title)
    if not slug:
        return empty

    query_slugs = [slug]
    if year is not None:
        query_slugs.append(f"{slug}_{year}")

    norm_target = re.sub(r"[^a-z0-9]+", " ", slug).strip()
    candidates: list[tuple[int, dict[str, str | None]]] = []

    for q_slug in query_slugs:
        try:
            resp = requests.get(
                f"{IMDB_SUGGEST_BASE}/{q_slug[0]}/{urllib.parse.quote(q_slug)}.json",
                timeout=timeout,
            )
            resp.raise_for_status()
            payload = resp.json()
        except Exception:
            continue

        for item in payload.get("d") or []:
            if not isinstance(item, dict):
                continue
            imdb_id = str(item.get("id") or "")
            if not imdb_id.startswith("tt"):
                continue
            raw_img = (item.get("i") or {}).get("imageUrl")
            norm_img = _normalize_poster_url(raw_img if isinstance(raw_img, str) else None)
            if not norm_img:
                continue

            score = 0
            qid = str(item.get("qid") or "")
            if qid == "movie":
                score += 4
            elif qid in {"tvMovie", "video"}:
                score += 1

            cand_title = _imdb_slug(str(item.get("l") or "")).replace("_", " ")
            if cand_title == norm_target:
                score += 6
            elif norm_target and norm_target in cand_title:
                score += 2

            cand_year = item.get("y")
            if year is not None and isinstance(cand_year, int):
                if cand_year == year:
                    score += 6
                elif abs(cand_year - year) <= 1:
                    score += 2
                else:
                    score -= 3

            candidates.append(
                (
                    score,
                    {
                        "poster_url": _resize_imdb_poster(norm_img),
                        "imdb_id": imdb_id,
                    },
                )
            )
        if candidates and max(s for s, _ in candidates) >= 12:
            break

    if not candidates:
        return empty

    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return candidates[0][1]


def fetch_movie_enrichment(
    movie_id: int,
    title: str,
    year: int | None = None,
    omdb_api_key: str = "",
    tmdb_api_key: str = "",
    timeout: float = 5.0,
) -> MovieEnrichment:
    """Fetch poster, IMDb rating, and trailer URL using TMDB/OMDb/IMDb with SVG fallback."""
    tmdb_info = _fetch_tmdb_details(movie_id, tmdb_api_key, timeout=timeout)
    omdb_info = _fetch_omdb_details(title, year, omdb_api_key, timeout=timeout)

    poster_url = tmdb_info["poster_url"] or omdb_info["poster_url"]
    imdb_id = tmdb_info["imdb_id"] or omdb_info["imdb_id"]

    if poster_url is None:
        imdb_fallback = _fetch_imdb_suggestion_details(title, year, timeout=timeout)
        poster_url = imdb_fallback["poster_url"]
        imdb_id = imdb_id or imdb_fallback["imdb_id"]

    is_fallback = poster_url is None
    if poster_url is None:
        poster_url = build_placeholder_poster(title, year)

    imdb_url = f"https://www.imdb.com/title/{imdb_id}/" if imdb_id else None
    trailer_url = tmdb_info["trailer_url"] or build_youtube_search_url(title, year)

    return MovieEnrichment(
        poster_url=poster_url,
        imdb_rating=omdb_info["imdb_rating"],
        imdb_id=imdb_id,
        rated=omdb_info["rated"],
        awards=omdb_info["awards"],
        trailer_url=trailer_url,
        tmdb_url=build_tmdb_url(movie_id),
        imdb_url=imdb_url,
        is_fallback_poster=is_fallback,
    )


def fetch_enrichments_batch(
    movies: Sequence[tuple[int, str, int | None]],
    omdb_api_key: str = "",
    tmdb_api_key: str = "",
    max_workers: int = 10,
    timeout: float = 4.0,
) -> dict[int, MovieEnrichment]:
    """Fetch enrichment metadata concurrently for multiple movies."""
    if not movies:
        return {}

    results: dict[int, MovieEnrichment] = {}
    workers = max(1, min(max_workers, len(movies)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        future_map = {
            pool.submit(
                fetch_movie_enrichment,
                movie_id,
                title,
                year,
                omdb_api_key,
                tmdb_api_key,
                timeout,
            ): movie_id
            for movie_id, title, year in movies
        }
        for future, movie_id in future_map.items():
            try:
                results[movie_id] = future.result()
            except Exception:
                # Never fail a batch if an individual lookup raises unexpectedly.
                match = next((m for m in movies if m[0] == movie_id), None)
                title = match[1] if match else f"Movie {movie_id}"
                year = match[2] if match else None
                results[movie_id] = MovieEnrichment(
                    poster_url=build_placeholder_poster(title, year),
                    imdb_rating=None,
                    imdb_id=None,
                    rated=None,
                    awards=None,
                    trailer_url=build_youtube_search_url(title, year),
                    tmdb_url=build_tmdb_url(movie_id),
                    imdb_url=None,
                    is_fallback_poster=True,
                )

    return results

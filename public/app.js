(() => {
  "use strict";

  const WATCHLIST_KEY = "netflix_recommender_watchlist_v1";

  const state = {
    activeMovieId: null,
    sortBy: "popularity",
    topN: 5,
    qualityWeight: 0.15,
    selectedGenres: new Set(),
    yearBounds: [1916, 2017],
    yearMin: 1916,
    yearMax: 2017,
    minRating: 0,
    watchlist: [],
  };

  const dom = {
    sidebar: document.getElementById("sidebar"),
    backdrop: document.getElementById("sidebar-backdrop"),
    openSidebarBtn: document.getElementById("open-sidebar-btn"),
    closeSidebarBtn: document.getElementById("close-sidebar-btn"),
    topNInput: document.getElementById("top-n-input"),
    topNVal: document.getElementById("top-n-val"),
    qualityInput: document.getElementById("quality-input"),
    qualityVal: document.getElementById("quality-val"),
    genrePicker: document.getElementById("genre-picker"),
    genresCount: document.getElementById("genres-count"),
    resetFiltersBtn: document.getElementById("reset-filters-btn"),
    yearMinInput: document.getElementById("year-min-input"),
    yearMaxInput: document.getElementById("year-max-input"),
    minRatingInput: document.getElementById("min-rating-input"),
    minRatingVal: document.getElementById("min-rating-val"),
    watchlistCount: document.getElementById("watchlist-count"),
    watchlistContainer: document.getElementById("watchlist-container"),
    watchlistActions: document.getElementById("watchlist-actions"),
    exportWatchlistBtn: document.getElementById("export-watchlist-btn"),
    clearWatchlistBtn: document.getElementById("clear-watchlist-btn"),
    searchForm: document.getElementById("search-form"),
    searchInput: document.getElementById("search-input"),
    surpriseBtn: document.getElementById("surprise-btn"),
    statusBanner: document.getElementById("status-banner"),
    alternativesRow: document.getElementById("alternatives-row"),
    quickPicksRow: document.getElementById("quick-picks-row"),
    spotlightSection: document.getElementById("spotlight-section"),
    sectionTitle: document.getElementById("section-title"),
    sectionCount: document.getElementById("section-count"),
    sortSegmented: document.getElementById("sort-segmented"),
    emptyState: document.getElementById("empty-state"),
    movieGrid: document.getElementById("movie-grid"),
  };

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function createStarIcon() {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("width", "12");
    svg.setAttribute("height", "12");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("fill", "#d9a441");
    svg.setAttribute("aria-hidden", "true");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute(
      "d",
      "M12 2l3.09 6.26L22 9.27l-5 4.87 1.18 6.88L12 17.77l-6.18 3.25L7 14.14 2 9.27l6.91-1.01L12 2z"
    );
    svg.appendChild(path);
    return svg;
  }

  function loadWatchlist() {
    try {
      const raw = localStorage.getItem(WATCHLIST_KEY);
      const parsed = raw ? JSON.parse(raw) : [];
      if (Array.isArray(parsed)) {
        state.watchlist = parsed.filter((x) => x && typeof x.movie_id === "number");
      }
    } catch {
      state.watchlist = [];
    }
  }

  function saveWatchlist() {
    try {
      localStorage.setItem(WATCHLIST_KEY, JSON.stringify(state.watchlist));
    } catch {
      // Ignore storage quota errors in restricted browsing contexts.
    }
  }

  function isInWatchlist(movieId) {
    return state.watchlist.some((item) => item.movie_id === movieId);
  }

  function toggleWatchlist(movie) {
    if (isInWatchlist(movie.movie_id)) {
      state.watchlist = state.watchlist.filter((item) => item.movie_id !== movie.movie_id);
    } else {
      state.watchlist.push({
        movie_id: movie.movie_id,
        title: movie.title,
        display_title: movie.display_title,
        year: movie.year,
        genres: movie.genres || [],
        vote_average: movie.vote_average,
        directors: movie.directors || [],
      });
    }
    saveWatchlist();
    renderWatchlist();
    syncWatchlistButtons();
  }

  function syncWatchlistButtons() {
    document.querySelectorAll("[data-wl-id]").forEach((btn) => {
      const id = Number(btn.getAttribute("data-wl-id"));
      const saved = isInWatchlist(id);
      const isSpotlight = btn.getAttribute("data-wl-role") === "spotlight";
      btn.textContent = isSpotlight
        ? saved
          ? "Saved in watchlist"
          : "Add to watchlist"
        : saved
          ? "Saved"
          : "Save";
    });
  }

  function renderWatchlist() {
    dom.watchlistCount.textContent = String(state.watchlist.length);
    dom.watchlistContainer.innerHTML = "";

    if (!state.watchlist.length) {
      dom.watchlistContainer.appendChild(
        el("p", "watchlist-empty", "Save films from any card to build a watchlist.")
      );
      dom.watchlistActions.classList.add("hidden");
      return;
    }

    dom.watchlistActions.classList.remove("hidden");
    state.watchlist.forEach((item) => {
      const row = el("div", "watchlist-item");
      const openBtn = el(
        "button",
        "btn btn-secondary btn-sm watchlist-item-btn",
        item.display_title || item.title
      );
      openBtn.type = "button";
      openBtn.addEventListener("click", () => {
        closeMobileSidebar();
        selectMovieById(item.movie_id);
      });

      const removeBtn = el("button", "btn btn-secondary btn-sm", "x");
      removeBtn.type = "button";
      removeBtn.title = "Remove from watchlist";
      removeBtn.addEventListener("click", () => toggleWatchlist(item));

      row.appendChild(openBtn);
      row.appendChild(removeBtn);
      dom.watchlistContainer.appendChild(row);
    });
  }

  function exportWatchlistCsv() {
    const header = ["movie_id", "title", "year", "genres", "vote_average", "directors"];
    const rows = state.watchlist.map((m) => [
      m.movie_id,
      m.title,
      m.year || "",
      (m.genres || []).join("; "),
      m.vote_average,
      (m.directors || []).join("; "),
    ]);
    const csvEscape = (v) => `"${String(v ?? "").replaceAll('"', '""')}"`;
    const csv = [header, ...rows].map((r) => r.map(csvEscape).join(",")).join("\n");
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "movie_watchlist.csv";
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  }

  function buildPosterFrame(movie) {
    const frame = el("div", "poster-frame");
    const fallback = el("div", "poster-fallback");
    fallback.appendChild(
      el("div", "poster-fallback-year", movie.year !== null ? movie.year : "Film")
    );
    fallback.appendChild(el("div", "poster-fallback-title", movie.title));
    fallback.appendChild(el("div", "poster-fallback-foot", "TMDB"));
    frame.appendChild(fallback);

    const enr = movie.enrichment;
    if (enr && !enr.is_fallback_poster && enr.poster_url) {
      const img = document.createElement("img");
      img.src = enr.poster_url;
      img.alt = `${movie.display_title} poster`;
      img.loading = "lazy";
      img.referrerPolicy = "no-referrer";
      img.addEventListener("error", () => {
        img.remove();
      });
      frame.appendChild(img);
    }
    return frame;
  }

  function renderSpotlight(movie) {
    dom.spotlightSection.innerHTML = "";
    dom.spotlightSection.classList.remove("hidden");

    const grid = el("div", "spotlight-grid");
    grid.appendChild(buildPosterFrame(movie));

    const rightCol = el("div");
    const panel = el("div", "spotlight-panel");
    panel.appendChild(el("h2", "spotlight-title", movie.title));

    if (movie.tagline) {
      panel.appendChild(el("p", "spotlight-tagline", `\u201C${movie.tagline}\u201D`));
    }

    const metaRow = el("div", "spotlight-meta");
    const addMetaSpan = (text) => metaRow.appendChild(el("span", "", text));
    const parts = [];
    if (movie.year !== null) parts.push(String(movie.year));
    if (movie.runtime) parts.push(`${movie.runtime} min`);
    if (movie.enrichment && movie.enrichment.rated) parts.push(movie.enrichment.rated);
    if (parts.length) addMetaSpan(parts.join(" \u00B7 "));

    if (movie.vote_average > 0) {
      const tmdbScore = el("span", "rating-text");
      tmdbScore.appendChild(createStarIcon());
      tmdbScore.appendChild(
        document.createTextNode(
          `${movie.vote_average.toFixed(1)} TMDB (${movie.vote_count.toLocaleString()})`
        )
      );
      metaRow.appendChild(tmdbScore);
    }

    if (movie.enrichment && movie.enrichment.imdb_rating) {
      metaRow.appendChild(el("span", "rating-text", `${movie.enrichment.imdb_rating} IMDb`));
    }

    (movie.genres || []).slice(0, 4).forEach((g) => {
      metaRow.appendChild(el("span", "genre-chip", g));
    });
    panel.appendChild(metaRow);

    panel.appendChild(
      el("p", "spotlight-overview", movie.overview || "No overview available in the dataset.")
    );

    const credits = el("div", "spotlight-credits");
    const dirLabel = el("strong", "", "Director: ");
    credits.appendChild(dirLabel);
    credits.appendChild(
      document.createTextNode((movie.directors || []).join(", ") || "Unknown")
    );
    credits.appendChild(document.createElement("br"));
    credits.appendChild(el("strong", "", "Cast: "));
    credits.appendChild(
      document.createTextNode((movie.cast || []).slice(0, 5).join(", ") || "Not listed")
    );
    if (movie.enrichment && movie.enrichment.awards) {
      credits.appendChild(document.createElement("br"));
      credits.appendChild(el("strong", "", "Awards: "));
      credits.appendChild(document.createTextNode(movie.enrichment.awards));
    }
    panel.appendChild(credits);

    if (movie.enrichment) {
      const links = el("div", "link-row");
      const addExtLink = (label, href) => {
        if (!href) return;
        const a = el("a", "ext-link", label);
        a.href = href;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        links.appendChild(a);
      };
      addExtLink("Watch trailer", movie.enrichment.trailer_url);
      addExtLink("TMDB", movie.enrichment.tmdb_url);
      addExtLink("IMDb", movie.enrichment.imdb_url);
      panel.appendChild(links);
    }

    rightCol.appendChild(panel);

    const actions = el("div", "spotlight-actions");
    const wlBtn = el(
      "button",
      "btn btn-secondary",
      isInWatchlist(movie.movie_id) ? "Saved in watchlist" : "Add to watchlist"
    );
    wlBtn.type = "button";
    wlBtn.setAttribute("data-wl-id", String(movie.movie_id));
    wlBtn.setAttribute("data-wl-role", "spotlight");
    wlBtn.addEventListener("click", () => toggleWatchlist(movie));

    const browseBtn = el("button", "btn btn-secondary", "Back to browse");
    browseBtn.type = "button";
    browseBtn.addEventListener("click", () => clearSelection());

    actions.appendChild(wlBtn);
    actions.appendChild(browseBtn);
    rightCol.appendChild(actions);

    grid.appendChild(rightCol);
    dom.spotlightSection.appendChild(grid);
  }

  function renderMovieCard(item, options) {
    const movie = options.isRecommendation ? item.movie : item;
    const card = el("article", "movie-card");
    card.appendChild(buildPosterFrame(movie));

    const body = el("div", "movie-card-body");
    const titleEl = el("div", "movie-card-title", movie.title);
    titleEl.title = movie.display_title;
    body.appendChild(titleEl);

    const yearPrefix = movie.year !== null ? `${movie.year} \u00B7 ` : "";
    const genresStr = (movie.genres || []).slice(0, 2).join(", ") || "Film";
    body.appendChild(el("div", "movie-card-sub", `${yearPrefix}${genresStr}`));

    const metrics = el("div", "movie-card-metrics");
    if (options.isRecommendation && item.fit_percent !== undefined) {
      metrics.appendChild(el("span", "metric-match", `${item.fit_percent}% match`));
    }
    if (movie.vote_average > 0) {
      if (metrics.childNodes.length) metrics.appendChild(document.createTextNode("\u00B7"));
      const score = el("span", "metric-score");
      score.appendChild(createStarIcon());
      score.appendChild(document.createTextNode(movie.vote_average.toFixed(1)));
      metrics.appendChild(score);
    }
    if (movie.enrichment && movie.enrichment.imdb_rating) {
      if (metrics.childNodes.length) metrics.appendChild(document.createTextNode("\u00B7"));
      metrics.appendChild(el("span", "", `IMDb ${movie.enrichment.imdb_rating}`));
    }
    body.appendChild(metrics);

    const reasonText = options.isRecommendation
      ? item.reason
      : movie.directors && movie.directors.length
        ? `Dir: ${movie.directors[0]}`
        : "TMDB catalog";
    const reasonEl = el("div", "movie-card-reason", reasonText);
    reasonEl.title = reasonText;
    body.appendChild(reasonEl);

    card.appendChild(body);

    const actions = el("div", "card-actions");
    const primaryBtn = el(
      "button",
      "btn btn-primary",
      options.isRecommendation ? "More like this" : "Find similar"
    );
    primaryBtn.type = "button";
    primaryBtn.addEventListener("click", () => selectMovieById(movie.movie_id));

    const saveBtn = el("button", "btn btn-secondary", isInWatchlist(movie.movie_id) ? "Saved" : "Save");
    saveBtn.type = "button";
    saveBtn.setAttribute("data-wl-id", String(movie.movie_id));
    saveBtn.addEventListener("click", () => toggleWatchlist(movie));

    actions.appendChild(primaryBtn);
    actions.appendChild(saveBtn);
    card.appendChild(actions);
    return card;
  }

  function showSkeletons(count) {
    dom.emptyState.classList.add("hidden");
    dom.movieGrid.innerHTML = "";
    for (let i = 0; i < count; i += 1) {
      const card = el("div", "movie-card skeleton-card");
      card.appendChild(el("div", "poster-frame"));
      const body = el("div", "movie-card-body");
      body.appendChild(el("div", "skeleton-line"));
      body.appendChild(el("div", "skeleton-line"));
      body.appendChild(el("div", "skeleton-line"));
      card.appendChild(body);
      dom.movieGrid.appendChild(card);
    }
  }

  function renderAlternatives(alternatives) {
    dom.alternativesRow.innerHTML = "";
    if (!alternatives || !alternatives.length) {
      dom.alternativesRow.classList.add("hidden");
      return;
    }
    dom.alternativesRow.classList.remove("hidden");
    dom.alternativesRow.appendChild(el("span", "alt-label", "Other close matches:"));
    alternatives.forEach((alt) => {
      const btn = el("button", "btn btn-secondary btn-sm", alt.display_title);
      btn.type = "button";
      btn.addEventListener("click", () => selectMovieById(alt.movie_id, true));
      dom.alternativesRow.appendChild(btn);
    });
  }

  function filterParams() {
    const params = new URLSearchParams();
    if (state.selectedGenres.size) {
      params.set("genres", Array.from(state.selectedGenres).join(","));
    }
    params.set("min_rating", String(state.minRating));
    params.set("year_min", String(state.yearMin));
    params.set("year_max", String(state.yearMax));
    return params;
  }

  function updateUrlMovie(movieId) {
    const url = new URL(window.location.href);
    if (movieId !== null) {
      url.searchParams.set("movie", String(movieId));
    } else {
      url.searchParams.delete("movie");
    }
    window.history.replaceState({}, "", url);
  }

  async function loadBrowse() {
    state.activeMovieId = null;
    updateUrlMovie(null);
    dom.spotlightSection.classList.add("hidden");
    dom.sortSegmented.classList.remove("hidden");
    dom.statusBanner.classList.add("hidden");
    dom.alternativesRow.classList.add("hidden");

    const sortLabels = {
      popularity: "Popular",
      rating: "Top Rated",
      year: "Newest",
    };
    dom.sectionTitle.textContent = `Discover Movies \u00B7 ${sortLabels[state.sortBy] || "Popular"}`;
    dom.sectionCount.textContent = "";
    showSkeletons(10);

    const params = filterParams();
    params.set("sort_by", state.sortBy);
    params.set("limit", "10");

    try {
      const resp = await fetch(`/api/browse?${params.toString()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      dom.movieGrid.innerHTML = "";
      dom.sectionCount.textContent = `${data.count} titles`;

      if (!data.items || !data.items.length) {
        dom.emptyState.textContent = "No films match your current sidebar filters.";
        dom.emptyState.classList.remove("hidden");
        return;
      }

      data.items.forEach((movie) => {
        dom.movieGrid.appendChild(renderMovieCard(movie, { isRecommendation: false }));
      });
    } catch (err) {
      dom.movieGrid.innerHTML = "";
      dom.emptyState.textContent = `Could not load catalog (${err.message}).`;
      dom.emptyState.classList.remove("hidden");
    }
  }

  async function applyRecommendationResponse(data, keepAlternatives) {
    if (!data.found) {
      dom.statusBanner.textContent = data.message || "No matching film found.";
      dom.statusBanner.classList.remove("hidden");
      if (!keepAlternatives) renderAlternatives([]);
      return;
    }

    dom.statusBanner.classList.add("hidden");
    state.activeMovieId = data.source.movie_id;
    updateUrlMovie(data.source.movie_id);

    if (!keepAlternatives) {
      renderAlternatives(data.alternatives || []);
    }

    renderSpotlight(data.source);
    dom.sortSegmented.classList.add("hidden");
    dom.sectionTitle.textContent = `Similar to ${data.source.title}`;
    dom.sectionCount.textContent = `${data.recommendations.length} results`;
    dom.movieGrid.innerHTML = "";

    if (!data.recommendations.length) {
      dom.emptyState.textContent =
        "No similar titles match your active sidebar filters. Try widening the year range, lowering minimum rating, or clearing genre filters.";
      dom.emptyState.classList.remove("hidden");
      return;
    }

    dom.emptyState.classList.add("hidden");
    data.recommendations.forEach((rec) => {
      dom.movieGrid.appendChild(renderMovieCard(rec, { isRecommendation: true }));
    });
  }

  async function selectMovieById(movieId, keepAlternatives = false) {
    showSkeletons(state.topN);
    const params = filterParams();
    params.set("movie_id", String(movieId));
    params.set("top_n", String(state.topN));
    params.set("quality_weight", String(state.qualityWeight));

    try {
      const resp = await fetch(`/api/recommend?${params.toString()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      await applyRecommendationResponse(data, keepAlternatives);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      dom.movieGrid.innerHTML = "";
      dom.statusBanner.textContent = `Failed to load recommendations (${err.message}).`;
      dom.statusBanner.classList.remove("hidden");
    }
  }

  async function searchByQuery(query) {
    const trimmed = query.trim();
    if (!trimmed) {
      clearSelection();
      return;
    }
    showSkeletons(state.topN);
    const params = filterParams();
    params.set("q", trimmed);
    params.set("top_n", String(state.topN));
    params.set("quality_weight", String(state.qualityWeight));

    try {
      const resp = await fetch(`/api/recommend?${params.toString()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      await applyRecommendationResponse(data, false);
    } catch (err) {
      dom.movieGrid.innerHTML = "";
      dom.statusBanner.textContent = `Search failed (${err.message}).`;
      dom.statusBanner.classList.remove("hidden");
    }
  }

  async function surpriseMe() {
    showSkeletons(state.topN);
    const params = filterParams();
    params.set("top_n", String(state.topN));
    params.set("quality_weight", String(state.qualityWeight));

    try {
      const resp = await fetch(`/api/surprise?${params.toString()}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      await applyRecommendationResponse(data, false);
    } catch (err) {
      dom.movieGrid.innerHTML = "";
      dom.statusBanner.textContent = `Could not pick a random movie (${err.message}).`;
      dom.statusBanner.classList.remove("hidden");
    }
  }

  function clearSelection() {
    state.activeMovieId = null;
    dom.searchInput.value = "";
    renderAlternatives([]);
    loadBrowse();
  }

  function refreshActiveView() {
    if (state.activeMovieId !== null) {
      selectMovieById(state.activeMovieId, true);
    } else {
      loadBrowse();
    }
  }

  function syncFilterUI() {
    const [minB, maxB] = state.yearBounds;
    const active =
      state.selectedGenres.size > 0 ||
      state.minRating > 0 ||
      state.yearMin !== minB ||
      state.yearMax !== maxB;
    dom.resetFiltersBtn.classList.toggle("hidden", !active);
    dom.genresCount.textContent = state.selectedGenres.size
      ? `${state.selectedGenres.size} selected`
      : "All";
  }

  function openMobileSidebar() {
    dom.sidebar.classList.add("open");
    dom.backdrop.classList.remove("hidden");
  }

  function closeMobileSidebar() {
    dom.sidebar.classList.remove("open");
    dom.backdrop.classList.add("hidden");
  }

  function bindEvents() {
    dom.openSidebarBtn.addEventListener("click", openMobileSidebar);
    dom.closeSidebarBtn.addEventListener("click", closeMobileSidebar);
    dom.backdrop.addEventListener("click", closeMobileSidebar);

    dom.topNInput.addEventListener("input", () => {
      state.topN = Number(dom.topNInput.value);
      dom.topNVal.textContent = String(state.topN);
    });
    dom.topNInput.addEventListener("change", refreshActiveView);

    dom.qualityInput.addEventListener("input", () => {
      state.qualityWeight = Number(dom.qualityInput.value);
      dom.qualityVal.textContent = state.qualityWeight.toFixed(2);
    });
    dom.qualityInput.addEventListener("change", refreshActiveView);

    dom.minRatingInput.addEventListener("input", () => {
      state.minRating = Number(dom.minRatingInput.value);
      dom.minRatingVal.textContent = state.minRating.toFixed(1);
      syncFilterUI();
    });
    dom.minRatingInput.addEventListener("change", refreshActiveView);

    const onYearChange = () => {
      const [minB, maxB] = state.yearBounds;
      const vMin = Math.max(minB, Math.min(maxB, Number(dom.yearMinInput.value) || minB));
      const vMax = Math.max(vMin, Math.min(maxB, Number(dom.yearMaxInput.value) || maxB));
      state.yearMin = vMin;
      state.yearMax = vMax;
      dom.yearMinInput.value = String(vMin);
      dom.yearMaxInput.value = String(vMax);
      syncFilterUI();
      refreshActiveView();
    };
    dom.yearMinInput.addEventListener("change", onYearChange);
    dom.yearMaxInput.addEventListener("change", onYearChange);

    dom.resetFiltersBtn.addEventListener("click", () => {
      state.selectedGenres.clear();
      state.minRating = 0;
      state.yearMin = state.yearBounds[0];
      state.yearMax = state.yearBounds[1];
      dom.minRatingInput.value = "0";
      dom.minRatingVal.textContent = "0.0";
      dom.yearMinInput.value = String(state.yearMin);
      dom.yearMaxInput.value = String(state.yearMax);
      dom.genrePicker.querySelectorAll(".genre-toggle").forEach((b) => b.classList.remove("active"));
      syncFilterUI();
      refreshActiveView();
    });

    dom.searchForm.addEventListener("submit", (event) => {
      event.preventDefault();
      searchByQuery(dom.searchInput.value);
    });

    dom.surpriseBtn.addEventListener("click", () => surpriseMe());

    dom.sortSegmented.querySelectorAll(".seg-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        const sort = btn.getAttribute("data-sort");
        if (!sort || sort === state.sortBy) return;
        state.sortBy = sort;
        dom.sortSegmented.querySelectorAll(".seg-btn").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        loadBrowse();
      });
    });

    dom.exportWatchlistBtn.addEventListener("click", exportWatchlistCsv);
    dom.clearWatchlistBtn.addEventListener("click", () => {
      state.watchlist = [];
      saveWatchlist();
      renderWatchlist();
      syncWatchlistButtons();
    });
  }

  async function init() {
    loadWatchlist();
    renderWatchlist();
    bindEvents();

    try {
      const resp = await fetch("/api/meta");
      if (resp.ok) {
        const meta = await resp.json();
        if (Array.isArray(meta.year_bounds) && meta.year_bounds.length === 2) {
          state.yearBounds = [Number(meta.year_bounds[0]), Number(meta.year_bounds[1])];
          state.yearMin = state.yearBounds[0];
          state.yearMax = state.yearBounds[1];
          dom.yearMinInput.min = String(state.yearBounds[0]);
          dom.yearMinInput.max = String(state.yearBounds[1]);
          dom.yearMinInput.value = String(state.yearMin);
          dom.yearMaxInput.min = String(state.yearBounds[0]);
          dom.yearMaxInput.max = String(state.yearBounds[1]);
          dom.yearMaxInput.value = String(state.yearMax);
        }

        dom.genrePicker.innerHTML = "";
        (meta.genres || []).forEach((genre) => {
          const chip = el("button", "genre-toggle", genre);
          chip.type = "button";
          chip.addEventListener("click", () => {
            if (state.selectedGenres.has(genre)) {
              state.selectedGenres.delete(genre);
              chip.classList.remove("active");
            } else {
              state.selectedGenres.add(genre);
              chip.classList.add("active");
            }
            syncFilterUI();
            refreshActiveView();
          });
          dom.genrePicker.appendChild(chip);
        });

        dom.quickPicksRow.innerHTML = "";
        (meta.quick_picks || []).forEach((pick) => {
          const btn = el("button", "btn btn-secondary btn-sm", pick.title);
          btn.type = "button";
          btn.addEventListener("click", () => selectMovieById(pick.movie_id));
          dom.quickPicksRow.appendChild(btn);
        });
      }
    } catch {
      // Meta failure still allows browse/search endpoints to function with defaults.
    }

    syncFilterUI();
    const initialMovie = new URLSearchParams(window.location.search).get("movie");
    if (initialMovie && /^\d+$/.test(initialMovie)) {
      await selectMovieById(Number(initialMovie));
    } else {
      await loadBrowse();
    }
  }

  document.addEventListener("DOMContentLoaded", init);
})();

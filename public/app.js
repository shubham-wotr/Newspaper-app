(() => {
  const $ = (s) => document.querySelector(s);
  const front = $("#front");
  const pager = $("#pager");
  const EDITIONS = {
    world: { motto: "All the World's News, Fresh Each Morning" },
    india: { motto: "All of India's News, Fresh Each Morning" },
  };
  const editionSelect = $("#edition");
  let state = { page: 1, totalPages: 1, edition: localStorage.getItem("edition") || "world" };

  // URL of a front page: "/" for page 1 of the World Edition.
  function pageUrl(page) {
    const q = new URLSearchParams();
    if (state.edition !== "world") q.set("edition", state.edition);
    if (page > 1) q.set("page", page);
    return q.toString() ? `?${q}` : "/";
  }

  function setEdition(ed) {
    state.edition = EDITIONS[ed] ? ed : "world";
    editionSelect.value = state.edition;
    $("#motto").textContent = `"${EDITIONS[state.edition].motto}"`;
  }

  const ADS = [
    ["Advertisement", "Victory Bonds", "Support Our Nation"],
    ["Notice", "Read It Here First", "Wires from every continent, daily"],
    ["Advertisement", "Fine Fountain Pens", "Write your own headlines"],
    ["Classified", "Typesetter Wanted", "Steady hands, early mornings"],
    ["Advertisement", "Morning Coffee", "The companion of every reader"],
    ["Notice", "Subscribe Today", "Delivered to your doorstep at dawn"],
    ["Advertisement", "Wireless Radio Sets", "Hear the world tonight"],
    ["Classified", "Rooms To Let", "Quiet street, near the press house"],
    ["Advertisement", "Steam Liners", "Passage to every port"],
    ["Notice", "Letters To The Editor", "Your voice, in print"],
  ];

  const esc = (s) =>
    String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const clip = (s, n) => (!s || s.length <= n ? s : s.slice(0, n).replace(/\s+\S*$/, "") + "…");

  function ago(iso) {
    if (!iso) return "";
    const mins = Math.round((Date.now() - new Date(iso)) / 60000);
    if (mins < 1) return "just now";
    if (mins < 60) return `${mins} min ago`;
    const h = Math.round(mins / 60);
    if (h < 24) return `${h} hour${h > 1 ? "s" : ""} ago`;
    const d = Math.round(h / 24);
    return `${d} day${d > 1 ? "s" : ""} ago`;
  }

  function roman(n) {
    const map = [[1000, "M"], [900, "CM"], [500, "D"], [400, "CD"], [100, "C"], [90, "XC"], [50, "L"], [40, "XL"], [10, "X"], [9, "IX"], [5, "V"], [4, "IV"], [1, "I"]];
    let out = "";
    for (const [v, r] of map) while (n >= v) { out += r; n -= v; }
    return out;
  }

  function setMasthead() {
    const now = new Date();
    const start = new Date(now.getFullYear(), 0, 0);
    const dayOfYear = Math.floor((now - start) / 86400000);
    $("#volume").textContent = `VOL. ${roman(now.getFullYear() - 1900)}...NO. ${dayOfYear}`;
    $("#today").textContent = now
      .toLocaleDateString("en-US", { weekday: "long", month: "long", day: "numeric", year: "numeric" })
      .toUpperCase();
  }

  // Story links stay inside the paper: they open the in-app reader.
  const storyUrl = (id) => `?story=${encodeURIComponent(id)}&from=${state.page}&edition=${state.edition}`;
  const link = (a, inner) => `<a href="${storyUrl(a.id)}" data-story="${esc(a.id)}">${inner}</a>`;
  const byline = (a, cls = "byline") =>
    `<p class="${cls}">${a.author ? `By ${esc(a.author)} · ` : ""}<span class="src">${esc(a.source)}</span>${a.published ? ` · ${ago(a.published)}` : ""}</p>`;
  const figure = (a, caption) =>
    a.image
      ? `<figure><img src="${esc(a.image)}" alt="${esc(a.title)}" loading="lazy" referrerpolicy="no-referrer" onerror="this.closest('figure').remove()">${caption ? `<figcaption>${esc(caption)}</figcaption>` : ""}</figure>`
      : "";

  function sideStory(a, withImage) {
    return `<article class="story">
      ${withImage ? figure(a) : ""}
      ${link(a, `<h3>${esc(a.title)}</h3>`)}
      ${byline(a)}
      <p class="body-text">${esc(clip(a.summary, 320))}</p>
    </article>`;
  }

  function lowerStory(a, withImage) {
    return `<article class="story">
      ${withImage ? figure(a) : ""}
      ${link(a, `<h4>${esc(a.title)}</h4>`)}
      ${byline(a)}
      <p class="body-text">${esc(clip(a.summary, 240))}</p>
    </article>`;
  }

  function render(data) {
    const list = [...data.articles];
    if (!list.length) {
      front.innerHTML = `<p class="status">The wires are silent. Try again shortly.</p>`;
      return;
    }
    // Lead: the newest story that has a photograph.
    const li = Math.max(0, list.findIndex((a) => a.image));
    const lead = list.splice(li, 1)[0];
    const second = list.shift();
    const side = list.splice(0, 2);
    const rest = list;
    const ad = ADS[(data.page - 1) % ADS.length];

    front.innerHTML = `
      <div class="lead-head">
        ${link(lead, `<h2>${esc(lead.title)}</h2>`)}
        <p class="deck">${esc(lead.section)} Desk · Reported by ${esc(lead.source)}</p>
      </div>

      <div class="front-grid">
        <div class="col">
          ${byline(lead)}
          <p class="body-text dropcap">${esc(lead.summary || lead.title)}</p>
          <p>${link(lead, `<span class="read-on">Read the full report →</span>`)}</p>
          <div class="advert"><small>${ad[0]}</small><strong>${ad[1]}</strong><span>${ad[2]}</span></div>
        </div>
        <div class="col">
          ${figure(lead, `${lead.source}: ${lead.title}`)}
          ${second ? sideStory(second, !lead.image) : ""}
        </div>
        <div class="col">
          ${side.map((a, i) => sideStory(a, i === 0)).join("")}
        </div>
      </div>

      ${rest.length ? `<div class="section-rule">From the Wires</div>
      <div class="lower-grid">${rest.map((a, i) => lowerStory(a, i < 4)).join("")}</div>` : ""}
    `;
  }

  function renderPager() {
    const { page, totalPages } = state;
    let html = `<button class="nav" data-page="${page - 1}" ${page <= 1 ? "disabled" : ""}>← Previous</button>`;
    for (let p = 1; p <= totalPages; p++) {
      html += `<button data-page="${p}" ${p === page ? 'aria-current="page"' : ""} aria-label="Page ${p}">${p}</button>`;
    }
    html += `<button class="nav" data-page="${page + 1}" ${page >= totalPages ? "disabled" : ""}>Next →</button>`;
    pager.innerHTML = html;
    $("#page-label").textContent = `PAGE ${page} OF ${totalPages}`;
  }

  // ---------------------------------------------------------------- reader

  function renderStory(a) {
    const paras = a.overview.length ? a.overview : [a.summary || a.description || a.title];
    const deck = a.description && a.description !== paras[0] ? a.description : a.summary;
    const others = a.related || [];
    front.innerHTML = `
      <article class="reader">
        <p class="reader-nav"><a href="${pageUrl(state.page)}" data-back>← Back to page ${state.page}</a></p>
        <p class="kicker">${esc(a.section)} Desk · ${esc(a.source)}</p>
        <h2 class="reader-title">${esc(a.title)}</h2>
        ${deck && deck !== paras[0] ? `<p class="deck">${esc(deck)}</p>` : ""}
        <div class="reader-rule"></div>
        ${byline(a)}
        ${a.image ? `<figure class="reader-figure"><img src="${esc(a.image)}" alt="${esc(a.title)}" referrerpolicy="no-referrer" onerror="this.closest('figure').remove()"><figcaption>${esc(a.title)} — Photograph via ${esc(a.source)}</figcaption></figure>` : ""}

        <div class="section-rule">The Report in Brief</div>
        <div class="reader-body">
          ${paras.map((t, i) => `<p class="body-text${i === 0 ? " dropcap" : ""}">${esc(t)}</p>`).join("")}
        </div>
        ${a.scrapeError ? `<p class="notice">${esc(a.scrapeError)} Above is the outlet's own summary${others.length ? "; accounts from other wires follow below" : ""}.</p>` : ""}

        ${others.length ? `<div class="section-rule">As Reported Elsewhere</div>
        <div class="coverage">${others.map((r) => `
          <div class="cover-item">
            <p class="byline"><span class="src">${esc(r.source)}</span>${r.published ? ` · ${ago(r.published)}` : ""}</p>
            ${link(r, `<h4>${esc(r.title)}</h4>`)}
            <p class="body-text">${esc(clip(r.excerpt || r.summary, 300))}</p>
          </div>`).join("")}
        </div>` : ""}

        <p class="original"><a href="${esc(a.link)}" target="_blank" rel="noopener">Read the original at ${esc(a.source)} ↗</a></p>
      </article>`;
  }

  async function openStory(id, { push = true } = {}) {
    document.body.classList.add("reading", "loading");
    pager.hidden = true;
    front.innerHTML = `<p class="status">Sending a copy boy to fetch the story…</p>`;
    window.scrollTo({ top: 0 });
    if (push) history.pushState({ story: id }, "", storyUrl(id));
    try {
      const r = await fetch(`/api/article?id=${encodeURIComponent(id)}`);
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || r.status);
      renderStory(data);
      document.title = `${data.title} — The Daily Chronicle`;
    } catch (e) {
      front.innerHTML = `<p class="status">${esc(e.message)}</p><p class="reader-nav" style="text-align:center"><a href="/" data-back>← Back to the front page</a></p>`;
    } finally {
      document.body.classList.remove("loading");
    }
  }

  // ---------------------------------------------------------------- pages

  async function load(page, { push = true, refresh = false } = {}) {
    document.body.classList.add("loading");
    document.body.classList.remove("reading");
    pager.hidden = false;
    document.title = "The Daily Chronicle";
    try {
      const r = await fetch(`/api/news?edition=${state.edition}&page=${page}${refresh ? "&refresh=1" : ""}`);
      if (!r.ok) throw new Error(r.status);
      const data = await r.json();
      state = { ...state, page: data.page, totalPages: data.totalPages };
      render(data);
      renderPager();
      $("#sources").textContent = `Wire services: ${data.sources.join(", ")}`;
      $("#updated").textContent = `Last edition: ${new Date(data.updated).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
      if (push) history.pushState({ page: data.page }, "", pageUrl(data.page));
    } catch (e) {
      front.innerHTML = `<p class="status">The presses have jammed (${esc(e.message)}). Please try again.</p>`;
    } finally {
      document.body.classList.remove("loading");
    }
  }

  pager.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-page]");
    if (!b || b.disabled) return;
    load(+b.dataset.page);
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  front.addEventListener("click", (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; // let new-tab clicks through
    const s = e.target.closest("a[data-story]");
    const back = e.target.closest("a[data-back]");
    if (s) { e.preventDefault(); openStory(s.dataset.story); }
    else if (back) { e.preventDefault(); load(state.page); }
  });

  document.addEventListener("keydown", (e) => {
    if (e.target.matches("input, textarea")) return;
    if (document.body.classList.contains("reading")) {
      if (e.key === "Escape") load(state.page);
      return;
    }
    if (e.key === "ArrowRight" && state.page < state.totalPages) load(state.page + 1);
    if (e.key === "ArrowLeft" && state.page > 1) load(state.page - 1);
  });

  $("#refresh").addEventListener("click", () => load(1, { refresh: true }));

  editionSelect.addEventListener("change", () => {
    setEdition(editionSelect.value);
    localStorage.setItem("edition", state.edition);
    load(1);
    window.scrollTo({ top: 0, behavior: "smooth" });
  });

  function route(push) {
    const q = new URLSearchParams(location.search);
    const page = Math.min(Math.max(parseInt(q.get("page") || q.get("from"), 10) || 1, 1), 10);
    state.page = page;
    setEdition(q.get("edition") || localStorage.getItem("edition") || "world");
    if (q.get("story")) openStory(q.get("story"), { push });
    else load(page, { push });
  }
  window.addEventListener("popstate", () => route(false));

  setMasthead();
  route(false);
})();

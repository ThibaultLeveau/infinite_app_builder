(() => {
  document.documentElement.classList.add("js");
  const menu = document.querySelector(".mobile-nav");
  menu?.addEventListener("click", () => {
    const expanded = menu.getAttribute("aria-expanded") !== "true";
    menu.setAttribute("aria-expanded", String(expanded));
    document
      .querySelector("#docs-navigation")
      .classList.toggle("open", expanded);
  });
  const dialog = document.querySelector("#docs-search");
  const input = document.querySelector("#search-input");
  const results = document.querySelector("#search-results");
  const status = document.querySelector("#search-status");
  let index, pending;
  const open = () => {
    dialog.showModal();
    input.focus();
  };
  document.querySelector("[data-search-open]")?.addEventListener("click", open);
  document.addEventListener("keydown", (event) => {
    if (
      event.key === "/" &&
      !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
    ) {
      event.preventDefault();
      if (!dialog.open) open();
    }
  });
  input?.addEventListener("input", async () => {
    const query = input.value.toLocaleLowerCase().trim();
    results.replaceChildren();
    if (!query) {
      status.textContent = "Type a few words to find a guide.";
      return;
    }
    status.textContent = "Searching…";
    try {
      pending ??= fetch(input.dataset.index).then((response) => {
        if (!response.ok) throw new Error("Search index unavailable");
        return response.json();
      });
      index ??= await pending;
      if (query !== input.value.toLocaleLowerCase().trim()) return;
      const terms = query.split(/\s+/);
      const found = index.docs
        .filter((doc) =>
          terms.every((word) =>
            (doc.title + " " + doc.text).toLocaleLowerCase().includes(word),
          ),
        )
        .slice(0, 15);
      status.textContent = found.length
        ? `${found.length} results`
        : "No results. Try a different phrase.";
      for (const doc of found) {
        const link = document.createElement("a");
        link.href = new URL(
          doc.location,
          new URL(input.dataset.base, location.href),
        );
        link.textContent = doc.title;
        const excerpt = document.createElement("span");
        excerpt.textContent = doc.text.slice(0, 150) + "…";
        link.append(excerpt);
        results.append(link);
      }
    } catch {
      pending = undefined;
      status.textContent =
        "Search is unavailable. Use the guide navigation to continue.";
    }
  });
})();

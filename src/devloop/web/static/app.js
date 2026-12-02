/* Small progressive enhancements; the server owns all workspace state. */
(() => {
  document.documentElement.classList.add("js");
  const opener = document.querySelector("[data-sidebar-open]");
  const sidebar = document.querySelector("#sidebar");
  const backdrop = document.querySelector(".sidebar-backdrop");
  const workspace = document.querySelector(".workspace");
  const mobile = window.matchMedia("(max-width: 760px)");
  const syncNavigation = () => {
    const open =
      mobile.matches && document.body.classList.contains("sidebar-open");
    sidebar.inert = mobile.matches && !open;
    sidebar.setAttribute("aria-hidden", String(sidebar.inert));
    workspace.inert = open;
    if (backdrop) backdrop.hidden = !open;
    opener?.setAttribute("aria-expanded", String(open));
  };
  const setSidebar = (open) => {
    document.body.classList.toggle("sidebar-open", open);
    syncNavigation();
    if (open) sidebar?.querySelector("a")?.focus();
    else opener?.focus();
  };
  mobile.addEventListener("change", () => {
    document.body.classList.remove("sidebar-open");
    syncNavigation();
  });
  syncNavigation();
  opener?.addEventListener("click", () => setSidebar(true));
  document
    .querySelectorAll("[data-sidebar-close]")
    .forEach((el) => el.addEventListener("click", () => setSidebar(false)));
  document.addEventListener("keydown", (event) => {
    if (!document.body.classList.contains("sidebar-open")) return;
    if (event.key === "Escape") setSidebar(false);
    if (event.key !== "Tab") return;
    const controls = [...sidebar.querySelectorAll("a, button")].filter(
      (el) => el.offsetParent !== null,
    );
    const first = controls[0],
      last = controls[controls.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  });
})();

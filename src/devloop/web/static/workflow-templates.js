/* Transient preview only; the server validates and persists every selection. */
(() => {
  const select = document.getElementById("template_id");
  if (!select) return;
  const objective = document.getElementById("objective");
  function update() {
    document.querySelectorAll("[data-template-preview]").forEach((preview) => {
      preview.hidden = preview.dataset.templatePreview !== select.value;
    });
    objective.required = select.value !== "custom";
  }
  select.addEventListener("change", update);
  update();
})();

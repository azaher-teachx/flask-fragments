function styleAuthors(root) {
  if (!root || root.nodeType !== 1) return;
  if (root.matches && root.matches(".author")) root.classList.add("styled");
  if (root.querySelectorAll) {
    root.querySelectorAll(".author").forEach((node) => node.classList.add("styled"));
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".author").forEach((node) => node.classList.add("styled"));
});

document.addEventListener("fx:after-swap", (event) => {
  for (const node of event.detail.nodes || []) styleAuthors(node);
});

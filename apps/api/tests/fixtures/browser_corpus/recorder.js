// Records which element an action really reached: every click, input and change on an
// element carrying data-id is appended to window.__lia_events as "<type>:<id>".
window.__lia_events = [];
for (const type of ["click", "input", "change"]) {
  document.addEventListener(
    type,
    (event) => {
      const element = event.target instanceof Element ? event.target.closest("[data-id]") : null;
      if (element) window.__lia_events.push(`${type}:${element.dataset.id}`);
    },
    true,
  );
}

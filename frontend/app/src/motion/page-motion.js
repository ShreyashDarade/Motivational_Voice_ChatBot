// Two small things: buttons lean toward the pointer, and a call opens out of the button that started it.
const still = matchMedia("(prefers-reduced-motion: reduce)");

export function magnets(selector, pull = 0.28) {
  for (const element of document.querySelectorAll(selector)) {
    element.addEventListener("pointermove", (e) => {
      if (e.pointerType !== "mouse" || still.matches) return;
      const box = element.getBoundingClientRect();
      element.style.translate = `${(e.clientX - box.left - box.width / 2) * pull}px ${(e.clientY - box.top - box.height / 2) * pull}px`;
    });
    element.addEventListener("pointerleave", () => { element.style.translate = ""; });
  }
}

/** Runs `change` while a circle grows from (or shrinks to) the middle of `element`. */
export function openFrom(element, change, closing = false) {
  if (!document.startViewTransition || still.matches || document.hidden) return change();
  const box = element.getBoundingClientRect();
  const x = box.width ? box.left + box.width / 2 : innerWidth / 2, y = box.width ? box.top + box.height / 2 : innerHeight * 0.85;
  const circle = [`circle(0px at ${x}px ${y}px)`, `circle(${Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y))}px at ${x}px ${y}px)`];
  document.documentElement.toggleAttribute("data-closing", closing);
  document.startViewTransition(change).ready.then(() => document.documentElement.animate(
    { clipPath: closing ? circle.reverse() : circle },
    { duration: 750, easing: "cubic-bezier(.22, 1, .36, 1)", pseudoElement: `::view-transition-${closing ? "old" : "new"}(root)`, fill: "forwards" },
  ), () => {});
}

// Every .stage on the page: drag, click or arrow keys turn its cube; on release it settles on the nearest side.
// The landing page's cube also turns by itself, unless the visitor asked for reduced motion.
const REST = { x: -22, y: -32 }; // the angle the logo sits at: front face plus a little of two others

for (const stage of document.querySelectorAll(".stage")) {
  const cube = stage.querySelector(".cube");
  for (const side of ["front", "back", "right", "left", "top", "bottom"]) {
    const face = document.createElement("span");
    face.className = `face ${side}`;
    face.append(...[..."LETS"].map((letter) => Object.assign(document.createElement("b"), { textContent: letter })));
    cube.append(face);
  }

  let x = REST.x, y = REST.y, from = null;
  const draw = () => { cube.style.setProperty("--rx", `${x}deg`); cube.style.setProperty("--ry", `${y}deg`); };
  const settle = () => {
    x = Math.max(-90, Math.min(90, Math.round((x - REST.x) / 90) * 90)) + REST.x;
    y = Math.round((y - REST.y) / 90) * 90 + REST.y;
    draw();
  };

  const auto = stage.closest(".hero") && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (auto) {
    stage.classList.add("spin");
    let last;
    const turn = (now) => {
      const passed = Math.min(now - (last ?? now), 100); // a tab left in the background does not jump ahead
      last = now;
      if (!from?.moved) { y += passed * 0.03; x += (REST.x - x) * 0.04; draw(); } // one turn in 12 seconds
      requestAnimationFrame(turn);
    };
    requestAnimationFrame(turn);
  }

  stage.addEventListener("pointerdown", (e) => {
    from = { px: e.clientX, py: e.clientY, x, y, moved: false };
    stage.setPointerCapture(e.pointerId);
  });
  stage.addEventListener("pointermove", (e) => {
    if (!from) return;
    const dx = e.clientX - from.px, dy = e.clientY - from.py;
    from.moved ||= Math.hypot(dx, dy) > 5;
    if (!from.moved) return;
    stage.classList.add("dragging");
    y = from.y + dx * 0.5;
    x = Math.max(-110, Math.min(70, from.x - dy * 0.5));
    draw();
  });
  let dragged = false;
  const release = () => {
    if (!from) return;
    const clicked = !from.moved;
    dragged = from.moved;
    from = null;
    stage.classList.remove("dragging");
    if (auto) return; // the turning cube just carries on from where it was left
    if (clicked) { y += 360; draw(); } else settle();
  };
  stage.addEventListener("pointerup", release);
  stage.addEventListener("pointercancel", release);
  stage.addEventListener("click", (e) => { e.preventDefault(); if (dragged) e.stopPropagation(); }); // inside a link: a turn must not navigate, a drag must not act as a click on it
  stage.addEventListener("keydown", (e) => {
    const turn = { ArrowLeft: [0, -90], ArrowRight: [0, 90], ArrowUp: [90, 0], ArrowDown: [-90, 0], Enter: [0, 360], " ": [0, 360] }[e.key];
    if (!turn) return;
    e.preventDefault();
    x += turn[0];
    y += turn[1];
    settle();
  });
}

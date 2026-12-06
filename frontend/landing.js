/* =====================================================================
   LABIB — interactions de la page d'accueil
   - ombre de la barre de navigation au défilement
   - menu mobile
   - apparition progressive des sections
   - animation de l'illustration de routage (un chemin actif à la fois)
   ===================================================================== */
(function () {
  "use strict";

  // Barre de navigation : ajoute une ombre dès qu'on a défilé
  const nav = document.querySelector(".l-nav");
  const onScroll = () => nav.classList.toggle("scrolled", window.scrollY > 8);
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  // Menu mobile (bouton hamburger)
  const menuBtn = document.getElementById("landingMenu");
  const links = document.getElementById("landingLinks");
  menuBtn.addEventListener("click", () => {
    const open = links.classList.toggle("open");
    menuBtn.setAttribute("aria-expanded", String(open));
  });
  links.querySelectorAll("a").forEach((a) =>
    a.addEventListener("click", () => {
      links.classList.remove("open");
      menuBtn.setAttribute("aria-expanded", "false");
    })
  );

  // Apparition des éléments .reveal quand ils entrent dans l'écran
  const revealEls = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window) {
    const io = new IntersectionObserver(
      (entries) => entries.forEach((e) => {
        if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
      }),
      { threshold: 0.12 }
    );
    revealEls.forEach((el) => io.observe(el));
  } else {
    revealEls.forEach((el) => el.classList.add("in"));
  }

  // Illustration : on fait passer le chemin actif d'un prompt à l'autre
  const routes = document.querySelectorAll("#activeRoutes .flow-active");
  const cards = document.querySelectorAll(".prompt-card rect");
  let current = 0;
  function showRoute(i) {
    routes.forEach((r, k) => r.setAttribute("opacity", k === i ? "1" : "0"));
    cards.forEach((c, k) => {
      c.setAttribute("stroke", k === i ? routes[k].getAttribute("stroke") : "#e7e2d8");
      c.setAttribute("stroke-width", k === i ? "2" : "1");
    });
  }
  if (routes.length) {
    showRoute(0);
    if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setInterval(() => { current = (current + 1) % routes.length; showRoute(current); }, 2600);
    }
  }

  /* -------------------------------------------------------------------
     Labib en relief : l'image s'incline en perspective vers la souris.
     Sans souris (ou sur mobile), un léger balancement automatique.
     ------------------------------------------------------------------- */
  const tilt = document.querySelector(".l3d-tilt");
  const heroEl = document.querySelector(".hero3d");
  if (tilt && heroEl) {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
    let target = null;                         // position normalisée de la souris (-1 … 1)
    const cur = { x: 0, y: 0 };
    let raf = 0, inView = true;
    window.addEventListener("pointermove", (e) => {
      const r = heroEl.getBoundingClientRect();
      if (e.clientY > r.bottom) { target = null; return; }
      target = {
        x: Math.max(-1, Math.min(1, (e.clientX - (r.left + r.width / 2)) / (r.width / 2))),
        y: Math.max(-1, Math.min(1, (e.clientY - (r.top + r.height / 2)) / (r.height / 2)))
      };
    }, { passive: true });
    document.documentElement.addEventListener("pointerleave", () => (target = null));

    const frame = (now) => {
      raf = 0;
      if (!inView) return;
      const t = now / 1000;
      // Cible : la souris, sinon un balancement lent
      const goal = target || { x: Math.sin(t * 0.5) * 0.55, y: Math.sin(t * 0.37) * 0.25 };
      cur.x += (goal.x - cur.x) * 0.08;
      cur.y += (goal.y - cur.y) * 0.08;
      tilt.style.transform = `rotateY(${cur.x * 24}deg) rotateX(${-cur.y * 12}deg)`;
      raf = requestAnimationFrame(frame);
    };
    if (!reduce.matches) {
      raf = requestAnimationFrame(frame);
      if ("IntersectionObserver" in window) {
        new IntersectionObserver((en) => {
          inView = en[en.length - 1].isIntersecting;
          if (inView && !raf) raf = requestAnimationFrame(frame);
        }).observe(heroEl);
      }
    }
  }
})();

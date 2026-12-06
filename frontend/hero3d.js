/* =====================================================================
   LABIB — « Green Planet » 3D de la page d'accueil (three.js)
   Entièrement procédurale (aucun fichier de modèle ni texture) :
   - une planète : océans bleu combinaison, continents vert cape,
     côtes couleur sable, quadrillage léger « réseau de données » ;
   - une atmosphère lumineuse sur le pourtour ;
   - des arcs de routage animés entre des nœuds :
       vert  = requête traitée en local (modèle léger)
       bleu  = modèle moyen dans un datacenter
       brun  = modèle puissant dans un datacenter
     une impulsion lumineuse parcourt chaque arc = une requête routée ;
   - un anneau de particules = le flux de requêtes.
   Repli automatique (orbe CSS) si WebGL ou three.js sont indisponibles.
   ===================================================================== */
(function () {
  "use strict";

  const host = document.getElementById("core3d");
  const hero = document.querySelector(".hero3d");
  if (!host || !hero) return;

  function fallback() { hero.classList.add("no-webgl"); }
  if (!window.THREE) return fallback();
  const THREE = window.THREE;

  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "low-power" });
  } catch (e) { return fallback(); }
  if (!renderer.getContext()) return fallback();

  const LOOP = 24;                       // un tour complet, synchronisé avec l'anneau de mots
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);
  host.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(34, 1, 0.1, 50);
  camera.position.set(0, 0.5, 7.4);
  camera.lookAt(0, 0.1, 0);
  const time = { value: 0 };
  const LIGHT = new THREE.Vector3(-0.6, 0.7, 0.8).normalize();

  const world = new THREE.Group();        // tout ce qui tourne avec la planète
  world.position.y = 0.32;
  world.rotation.z = 0.32;                // axe incliné, comme la Terre
  scene.add(world);

  /* ---------- Bruit 3D (GLSL) partagé ---------- */
  const NOISE = `
    float hash3(vec3 p){ return fract(sin(dot(p, vec3(127.1,311.7,74.7)))*43758.5453); }
    float vnoise(vec3 p){
      vec3 i=floor(p), f=fract(p); vec3 u=f*f*(3.0-2.0*f);
      return mix(mix(mix(hash3(i),hash3(i+vec3(1,0,0)),u.x), mix(hash3(i+vec3(0,1,0)),hash3(i+vec3(1,1,0)),u.x),u.y),
                 mix(mix(hash3(i+vec3(0,0,1)),hash3(i+vec3(1,0,1)),u.x), mix(hash3(i+vec3(0,1,1)),hash3(i+vec3(1,1,1)),u.x),u.y),u.z);
    }
    float fbm(vec3 p){ float a=0.5, s=0.0; for(int k=0;k<5;k++){ s+=a*vnoise(p); p*=2.03; a*=0.5; } return s; }`;

  /* ---------- La planète ---------- */
  const R = 1.15;
  const planetMat = new THREE.ShaderMaterial({
    uniforms: { uTime: time, uLight: { value: LIGHT } },
    vertexShader: `
      varying vec3 vObj; varying vec3 vNormalW; varying vec3 vView;
      void main(){
        vObj = normalize(position);
        vNormalW = normalize(mat3(modelMatrix) * normal);
        vec4 wp = modelMatrix * vec4(position,1.0);
        vView = normalize(cameraPosition - wp.xyz);
        gl_Position = projectionMatrix * viewMatrix * wp;
      }`,
    fragmentShader: `
      precision highp float;
      uniform float uTime; uniform vec3 uLight;
      varying vec3 vObj; varying vec3 vNormalW; varying vec3 vView;
      ${NOISE}
      void main(){
        float n = fbm(vObj*1.7 + vec3(3.1,0.0,1.7));
        float land  = smoothstep(0.545, 0.565, n);
        float coast = smoothstep(0.52, 0.545, n) * (1.0 - land);
        float high  = smoothstep(0.64, 0.74, n);

        vec3 oceanDeep = vec3(0.027, 0.42, 0.58);     // #07769c
        vec3 ocean     = vec3(0.035, 0.58, 0.76);     // #0993c1
        vec3 sand      = vec3(0.97, 0.78, 0.60);      // #f7c799
        vec3 green     = vec3(0.36, 0.52, 0.24);      // #617b40
        vec3 forest    = vec3(0.20, 0.28, 0.19);      // #334831

        vec3 col = mix(oceanDeep, ocean, smoothstep(0.30, 0.50, n));
        col = mix(col, sand, coast);
        col = mix(col, mix(green, forest, high), land);

        // Quadrillage discret (méridiens / parallèles) : le « réseau »
        float lon = atan(vObj.z, vObj.x) / 6.28318 * 24.0;
        float lat = asin(clamp(vObj.y,-1.0,1.0)) / 3.14159 * 12.0;
        float grid = max(1.0 - smoothstep(0.0, 0.04, abs(fract(lon)-0.5)*2.0 - 0.96),
                         1.0 - smoothstep(0.0, 0.04, abs(fract(lat)-0.5)*2.0 - 0.96));
        col = mix(col, sand, grid * 0.18);

        // Éclairage doux + rim lumineux couleur sable
        vec3 N = normalize(vNormalW);
        float diff = 0.55 + 0.55*max(dot(N, uLight), 0.0);
        float fres = pow(1.0 - max(dot(N, normalize(vView)), 0.0), 2.2);
        col = col*diff + fres*vec3(0.36,0.30,0.22);
        gl_FragColor = vec4(col, 1.0);
      }`
  });
  const planetGeo = new THREE.SphereGeometry(R, 128, 96);
  world.add(new THREE.Mesh(planetGeo, planetMat));

  /* ---------- Atmosphère (halo sur le pourtour) ---------- */
  const atmoMat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.BackSide, blending: THREE.AdditiveBlending,
    vertexShader: `
      varying vec3 vN; varying vec3 vV;
      void main(){
        vN = normalize(normalMatrix * normal);
        vec4 mv = modelViewMatrix * vec4(position,1.0);
        vV = normalize(-mv.xyz);
        gl_Position = projectionMatrix * mv;
      }`,
    fragmentShader: `
      varying vec3 vN; varying vec3 vV;
      void main(){
        float i = pow(0.68 - dot(vN, vV), 3.0);
        gl_FragColor = vec4(vec3(0.42,0.66,0.74), 1.0) * clamp(i,0.0,1.0) * 0.75;
      }`
  });
  const atmoGeo = new THREE.SphereGeometry(R * 1.16, 64, 48);
  const atmo = new THREE.Mesh(atmoGeo, atmoMat);
  atmo.position.copy(world.position);
  scene.add(atmo);

  /* ---------- Nœuds et arcs de routage ---------- */
  // Position (latitude, longitude en degrés) → point sur la sphère
  const toVec = (lat, lon, r = R) => {
    const la = THREE.MathUtils.degToRad(lat), lo = THREE.MathUtils.degToRad(lon);
    return new THREE.Vector3(r * Math.cos(la) * Math.cos(lo), r * Math.sin(la), r * Math.cos(la) * Math.sin(lo));
  };
  // Nœuds : « PC » (petits, verts) et « datacenters » (plus gros, sable)
  const PCS = [[36, 10], [48, -70], [-20, 30], [10, 120], [-35, -50], [55, 160], [20, -120], [-5, 75]];
  const DCS = [[40, -100], [52, 5], [30, 115], [-28, 150]];
  const nodeGeo = new THREE.SphereGeometry(1, 16, 12);
  const pcMat = new THREE.MeshBasicMaterial({ color: 0xe7eedd });
  const dcMat = new THREE.MeshBasicMaterial({ color: 0xf7c799 });
  PCS.forEach(([a, b]) => { const m = new THREE.Mesh(nodeGeo, pcMat); m.position.copy(toVec(a, b, R * 1.005)); m.scale.setScalar(0.022); world.add(m); });
  DCS.forEach(([a, b]) => { const m = new THREE.Mesh(nodeGeo, dcMat); m.position.copy(toVec(a, b, R * 1.01)); m.scale.setScalar(0.04); world.add(m); });

  // Matériau d'arc : trait discret + impulsion lumineuse qui se déplace (uv.x = position le long de l'arc)
  const arcVert = `varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); }`;
  const arcFrag = `
    precision highp float;
    uniform float uTime; uniform float uSpeed; uniform float uOffset; uniform vec3 uColor;
    varying vec2 vUv;
    void main(){
      float head = fract(uTime*uSpeed + uOffset);
      float d = vUv.x - head; if (d > 0.0) d -= 1.0;           // traînée derrière la tête
      float pulse = exp(d * 9.0) * step(-0.6, d);
      float ends = smoothstep(0.0, 0.06, vUv.x) * smoothstep(1.0, 0.94, vUv.x);
      float a = (0.38 + pulse * 1.0) * ends;
      gl_FragColor = vec4(uColor * (0.8 + pulse*0.6), a);
    }`;
  const ROUTE_COLORS = { local: 0x7fae4f, medium: 0x26a6d1, powerful: 0xa4724f };
  const disposables = [nodeGeo, pcMat, dcMat];
  function addArc(from, to, kind, i) {
    const a = toVec(from[0], from[1]), b = toVec(to[0], to[1]);
    const dist = a.distanceTo(b);
    const mid = a.clone().add(b).multiplyScalar(0.5).normalize().multiplyScalar(R + 0.18 + dist * 0.28);
    const geo = new THREE.TubeGeometry(new THREE.QuadraticBezierCurve3(a, mid, b), 64, kind === "powerful" ? 0.018 : 0.013, 6, false);
    const mat = new THREE.ShaderMaterial({
      vertexShader: arcVert, fragmentShader: arcFrag, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { uTime: time, uSpeed: { value: 0.28 + (i % 4) * 0.06 }, uOffset: { value: (i * 0.37) % 1 }, uColor: { value: new THREE.Color(ROUTE_COLORS[kind]) } }
    });
    world.add(new THREE.Mesh(geo, mat));
    disposables.push(geo, mat);
  }
  // Routes locales (PC ↔ PC voisins), moyennes et puissantes (PC → datacenter)
  addArc(PCS[0], PCS[7], "local", 0);
  addArc(PCS[2], PCS[7], "local", 1);
  addArc(PCS[3], PCS[5], "local", 2);
  addArc(PCS[1], DCS[0], "medium", 3);
  addArc(PCS[0], DCS[1], "medium", 4);
  addArc(PCS[6], DCS[0], "medium", 5);
  addArc(PCS[3], DCS[2], "medium", 6);
  addArc(PCS[4], DCS[3], "powerful", 7);
  addArc(PCS[5], DCS[2], "powerful", 8);
  addArc(PCS[2], DCS[1], "local", 9);

  /* ---------- Anneau de particules (flux de requêtes) ---------- */
  const COUNT = 520;
  const pos = new Float32Array(COUNT * 3), col = new Float32Array(COUNT * 3);
  const palette = [new THREE.Color(0xf7c799), new THREE.Color(0x26a6d1), new THREE.Color(0x8fb06a)];
  for (let i = 0; i < COUNT; i++) {
    const ang = Math.random() * Math.PI * 2;
    const r = R * (1.55 + Math.random() * 0.35);
    pos.set([Math.cos(ang) * r, (Math.random() - 0.5) * 0.06, Math.sin(ang) * r], i * 3);
    const c = palette[i % 3];
    col.set([c.r, c.g, c.b], i * 3);
  }
  const ringGeo = new THREE.BufferGeometry();
  ringGeo.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  ringGeo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const ringMat = new THREE.PointsMaterial({ size: 0.028, vertexColors: true, transparent: true, opacity: 0.85, depthWrite: false });
  const ring = new THREE.Points(ringGeo, ringMat);
  ring.rotation.x = 1.22;                 // anneau incliné, comme celui d'une planète
  ring.rotation.z = -0.18;
  const ringHolder = new THREE.Group();
  ringHolder.position.copy(world.position);
  ringHolder.add(ring);
  scene.add(ringHolder);

  /* ---------- Animation ---------- */
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)");
  let visible = true, raf = 0;
  const t0 = performance.now();

  function resize() {
    const w = host.clientWidth, h = host.clientHeight;
    if (!w || !h) return;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  }
  function draw(t) {
    time.value = t;
    world.rotation.y = -(t / LOOP) * Math.PI * 2;      // un tour par LOOP
    ring.rotation.z = -0.18 - t * 0.12;                 // le flux tourne plus vite que la planète
    const bob = Math.sin(t * 0.6) * 0.05;
    world.position.y = 0.32 + bob;
    ringHolder.position.y = 0.32 + bob;
    atmo.position.y = 0.32 + bob;
    renderer.render(scene, camera);
  }
  function tick(now) {
    raf = 0;
    if (!visible) return;
    draw((now - t0) / 1000);
    if (!reduce.matches) raf = requestAnimationFrame(tick);
  }
  const schedule = () => { if (!raf) raf = requestAnimationFrame(tick); };

  resize();
  if ("ResizeObserver" in window) new ResizeObserver(() => { resize(); schedule(); }).observe(host);
  else window.addEventListener("resize", () => { resize(); schedule(); });
  // Pause quand le hero sort de l'écran : moins de calcul, moins d'énergie
  if ("IntersectionObserver" in window) {
    new IntersectionObserver((e) => { visible = e[e.length - 1].isIntersecting; if (visible) schedule(); }).observe(host);
  }
  if (reduce.addEventListener) reduce.addEventListener("change", schedule);
  hero.classList.add("webgl-ready");
  schedule();
})();

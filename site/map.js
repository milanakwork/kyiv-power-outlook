/* Карта «Де підзарядитися»: офіційні пункти незламності Києва.
   Leaflet і перелік місць завантажуємо лише тоді, коли людина догортала до карти. */
(function () {
  "use strict";

  // М'які кольори, що добре видно на темно-синій карті й не ріжуть око.
  var KINDS = {
    mall:   { label: "ТРЦ і магазини",   color: "#8FB3FF" },
    cafe:   { label: "Кафе й ресторани", color: "#FFAE8F" },
    public: { label: "Громадські місця", color: "#FFE29A" },
    edu:    { label: "Заклади освіти",   color: "#C9C2F2" },
    fuel:   { label: "АЗС",              color: "#9EE0CB" },
    other:  { label: "Інше",             color: "#B7BFD3" }
  };
  var state = { kind: "all", allday: false, official: false, me: null };
  var map, layer, places = [], extra = [];

  function $(id) { return document.getElementById(id); }
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]; }); }
  function plural(n, a, b, c) { var n10 = n % 10, n100 = n % 100; return n10 === 1 && n100 !== 11 ? a : n10 >= 2 && n10 <= 4 && (n100 < 12 || n100 > 14) ? b : c; }

  function loadScript(src) {
    return new Promise(function (ok, fail) { var s = document.createElement("script"); s.src = src; s.onload = ok; s.onerror = fail; document.head.appendChild(s); });
  }
  function loadCss(href) { var l = document.createElement("link"); l.rel = "stylesheet"; l.href = href; document.head.appendChild(l); }
  function loadPlaces() {
    return fetch("places.json", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .catch(function (e) {
        if (window.KPO_PLACES) return window.KPO_PLACES;
        return loadScript("places.js").then(function () { if (window.KPO_PLACES) return window.KPO_PLACES; throw e; });
      });
  }

  // Відстань по прямій, км (формула гаверсинусів)
  function km(a, b) {
    var R = 6371, r = Math.PI / 180, dLat = (b.lat - a.lat) * r, dLon = (b.lon - a.lon) * r;
    var x = Math.sin(dLat / 2) * Math.sin(dLat / 2) + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 2 * R * Math.asin(Math.sqrt(x));
  }
  function dist(d) { return d < 1 ? Math.round(d * 1000 / 10) * 10 + " м" : d.toFixed(1).replace(".", ",") + " км"; }

  function perks(p) {
    var out = [];
    if (p.generator) out.push("генератор");
    out.push("зарядка");
    if (p.internet) out.push("інтернет");
    if (p.heater) out.push("тепло");
    if (p.water) out.push("вода");
    if (p.ramp) out.push("пандус");
    return out.join(" · ");
  }
  function day(iso) { return new Intl.DateTimeFormat("uk-UA", { timeZone: "Europe/Kyiv", day: "numeric", month: "long", year: "numeric" }).format(new Date(iso.length === 10 ? iso + "T12:00:00Z" : iso)); }
  function route(p) { return "https://www.google.com/maps/dir/?api=1&destination=" + p.lat + "," + p.lon; }

  function popup(p) {
    if (p.osm) {
      return '<div class="pop"><p class="pop-t">' + esc(p.name) + '</p>' +
        '<p class="pop-k">' + esc(p.type) + ' · дані OpenStreetMap</p>' +
        (p.address ? '<p>' + esc(p.address) + '</p>' : "") +
        (p.hours ? '<p><b>' + esc(p.hours) + '</b></p>' : "") +
        '<p class="pop-warn">Не офіційний пункт незламності: чи є тут генератор, невідомо. Краще уточнити перед дорогою.</p>' +
        '<a href="' + route(p) + '" target="_blank" rel="noopener">Прокласти маршрут →</a></div>';
    }
    return '<div class="pop"><p class="pop-ok">Пункт незламності · перевірено містом</p><p class="pop-t">' + esc(p.name) + '</p>' +
      '<p class="pop-k">' + esc(p.type || KINDS[p.kind].label) + (p.district ? " · " + esc(p.district) + " р-н" : "") + '</p>' +
      (p.address ? '<p>' + esc(p.address) + '</p>' : "") +
      '<p><b>' + (p.allday ? "Цілодобово" : esc(p.hours || "За графіком")) + '</b></p>' +
      '<p class="pop-p">' + esc(perks(p)) + '</p>' +
      (p.edited ? '<p class="pop-k">Дані міста про це місце: ' + day(p.edited) + '</p>' : "") +
      '<a href="' + route(p) + '" target="_blank" rel="noopener">Прокласти маршрут →</a></div>';
  }

  function visible() {
    var ok = function (p) { return state.kind === "all" || p.kind === state.kind; };
    var a = places.filter(function (p) { return ok(p) && (!state.allday || p.allday); });
    // Цілодобовість у OpenStreetMap записана як "24/7"
    var b = state.official ? [] : extra.filter(function (p) { return ok(p) && (!state.allday || /24\/7/.test(p.hours)); });
    return { official: a, extra: b };
  }

  function render() {
    var v = visible();
    layer.clearLayers();
    // Спершу непевні (порожнисті кільця), зверху — офіційні (суцільні точки)
    v.extra.forEach(function (p) {
      var k = KINDS[p.kind] || KINDS.other;
      L.circleMarker([p.lat, p.lon], {
        radius: 4.5, color: k.color, weight: 1.6, opacity: 0.75, fillColor: "#2B3852", fillOpacity: 0.6
      }).bindPopup(popup(p)).addTo(layer);
    });
    v.official.forEach(function (p) {
      var k = KINDS[p.kind] || KINDS.other;
      L.circleMarker([p.lat, p.lon], {
        radius: p.kind === "mall" || p.kind === "cafe" ? 7 : 6,
        color: "#1F2A40", weight: 1.5, fillColor: k.color, fillOpacity: 0.95
      }).bindPopup(popup(p)).addTo(layer);
    });
    var n = v.official.length, m = v.extra.length;
    $("map-count").textContent = n + " " + plural(n, "пункт незламності", "пункти незламності", "пунктів незламності") + (m ? " і " + m + " " + plural(m, "заклад", "заклади", "закладів") + " без перевірки" : "");
    renderNear(v.official.concat(v.extra));
  }

  function renderNear(list) {
    var box = $("map-near");
    if (!state.me) { box.hidden = true; return; }
    var near = list.map(function (p) { return { p: p, d: km(state.me, p) }; })
      .sort(function (a, b) { return a.d - b.d; }).slice(0, 5);
    box.hidden = false;
    box.innerHTML = '<p class="strong">Найближчі до вас</p><ol>' + near.map(function (n) {
      return '<li><button type="button" data-id="' + esc(n.p.id) + '"><span>' + esc(n.p.name) +
        '</span><span class="muted">' + dist(n.d) + (n.p.osm ? " · генератор не перевірено" : " · пункт незламності") + (n.p.allday ? " · цілодобово" : "") + '</span></button></li>';
    }).join("") + "</ol>";
    box.querySelectorAll("button").forEach(function (b) {
      b.addEventListener("click", function () {
        var p = places.concat(extra).find(function (x) { return x.id === b.dataset.id; });
        map.setView([p.lat, p.lon], 16);
        L.popup().setLatLng([p.lat, p.lon]).setContent(popup(p)).openOn(map);
      });
    });
  }

  function controls() {
    var chips = $("map-kinds");
    var items = [["all", "Усі"]].concat(Object.keys(KINDS).map(function (k) { return [k, KINDS[k].label]; }));
    chips.innerHTML = items.map(function (it) {
      var dot = it[0] === "all" ? "" : '<i style="background:' + KINDS[it[0]].color + '"></i>';
      return '<button type="button" class="chip' + (it[0] === "all" ? " on" : "") + '" data-kind="' + it[0] + '" aria-pressed="' + (it[0] === "all") + '">' + dot + esc(it[1]) + "</button>";
    }).join("");
    chips.addEventListener("click", function (e) {
      var b = e.target.closest("button"); if (!b) return;
      state.kind = b.dataset.kind;
      chips.querySelectorAll("button").forEach(function (x) { var on = x === b; x.classList.toggle("on", on); x.setAttribute("aria-pressed", on); });
      render();
    });
    $("map-allday").addEventListener("change", function (e) { state.allday = e.target.checked; render(); });
    $("map-official").addEventListener("change", function (e) { state.official = e.target.checked; render(); });
    $("map-me").addEventListener("click", function () {
      var btn = this;
      if (!navigator.geolocation) { $("map-hint").textContent = "Ваш браузер не вміє визначати місцеперебування."; return; }
      btn.disabled = true; btn.textContent = "Шукаю…";
      navigator.geolocation.getCurrentPosition(function (pos) {
        state.me = { lat: pos.coords.latitude, lon: pos.coords.longitude };
        btn.disabled = false; btn.textContent = "Поруч зі мною";
        L.circleMarker([state.me.lat, state.me.lon], { radius: 8, color: "#fff", weight: 3, fillColor: "#2F8CFF", fillOpacity: 1 }).addTo(map).bindTooltip("Ви тут");
        map.setView([state.me.lat, state.me.lon], 14);
        render();
      }, function () {
        btn.disabled = false; btn.textContent = "Поруч зі мною";
        $("map-hint").textContent = "Не вдалося визначити, де ви. Дозвольте доступ до геолокації або знайдіть місце на карті вручну.";
      }, { enableHighAccuracy: false, timeout: 10000, maximumAge: 300000 });
    });
  }

  function init() {
    loadCss("vendor/leaflet/leaflet.css");
    Promise.all([loadScript("vendor/leaflet/leaflet.js"), loadPlaces()]).then(function (res) {
      var d = res[1];
      places = d.places || [];
      extra = (d.osm || []).map(function (r, i) {
        return { id: "o" + i, osm: true, lat: r[0], lon: r[1], name: r[2], type: r[3], kind: r[4], address: r[5], hours: r[6], allday: /24\/7/.test(r[6] || "") };
      });
      map = L.map("map", { preferCanvas: true, scrollWheelZoom: false, zoomControl: true }).setView([50.45, 30.52], 11);
      // Підкладка OpenStreetMap; темно-синій вигляд робить CSS-фільтр (style.css).
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
      }).addTo(map);
      map.on("focus", function () { map.scrollWheelZoom.enable(); });
      map.on("blur", function () { map.scrollWheelZoom.disable(); });
      layer = L.layerGroup().addTo(map);
      var fresh = [];
      if (d.source_updated) fresh.push("Місто востаннє оновило перелік " + day(d.source_updated));
      if (d.fetched_at) fresh.push("ми перевіряємо його щодня, востаннє — " + day(d.fetched_at));
      if (fresh.length) {
        var t = fresh.join("; ");
        $("map-fresh").textContent = /\.$/.test(t) ? t : t + ".";
        $("map-updated").textContent = "";
      }
      controls();
      render();
    }).catch(function (err) {
      console.error(err);
      $("map-count").textContent = "Не вдалося завантажити карту.";
    });
  }

  var target = $("charge");
  if (!target) return;
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (es) {
      if (es.some(function (e) { return e.isIntersecting; })) { io.disconnect(); init(); }
    }, { rootMargin: "400px 0px" });
    io.observe(target);
  } else {
    init();
  }
})();

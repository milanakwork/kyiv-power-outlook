/* Карта «Де підзарядитися»: офіційні пункти незламності Києва.
   Leaflet і перелік місць завантажуємо лише тоді, коли людина догортала до карти. */
(function () {
  "use strict";

  // М'які кольори, що добре видно на темно-синій карті й не ріжуть око.
  var KINDS = {
    mall:   { label: "ТРЦ і магазини",   color: "#C9E45A" },
    cafe:   { label: "Кафе й ресторани", color: "#FFAE8F" },
    public: { label: "Громадські місця", color: "#FFD9A0" },
    edu:    { label: "Заклади освіти",   color: "#C9C2F2" },
    fuel:   { label: "АЗС",              color: "#9EE0CB" },
    other:  { label: "Інше",             color: "#BDBBB4" }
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

  // Близькі точки об'єднуємо в кружечок із числом: сітка в екранних пікселях
  // поточного масштабу. Від масштабу 15 (вулиці) показуємо кожне місце окремо.
  var CELL = 64, CLUSTER_UNTIL = 15;
  function groups(list) {
    if (map.getZoom() >= CLUSTER_UNTIL) return list.map(function (p) { return [p]; });
    var z = map.getZoom(), cells = {};
    list.forEach(function (p) {
      var pt = map.project([p.lat, p.lon], z), k = Math.floor(pt.x / CELL) + ":" + Math.floor(pt.y / CELL);
      (cells[k] = cells[k] || []).push(p);
    });
    return Object.keys(cells).map(function (k) { return cells[k]; });
  }
  // Один кружечок на клітинку: число — усі місця в ній; лаймовий, якщо серед них
  // є пункт незламності (тоді він же й показаний дрібним рядком «N офіц.»).
  function cluster(g) {
    var lat = 0, lon = 0, off = 0;
    g.forEach(function (p) { lat += p.lat; lon += p.lon; if (!p.osm) off++; });
    var n = g.length, size = n < 10 ? 30 : n < 100 ? 36 : 42;
    var mk = L.marker([lat / n, lon / n], {
      icon: L.divIcon({ className: "map-cl" + (off ? " off" : ""), iconSize: [size, size], html: "<span>" + n + "</span>" }),
      zIndexOffset: off ? 1000 : 0, keyboard: true
    }).on("click", function () {
      map.fitBounds(L.latLngBounds(g.map(function (p) { return [p.lat, p.lon]; })), { padding: [40, 40], maxZoom: CLUSTER_UNTIL });
    }).addTo(layer);
    if (mk.getElement()) mk.getElement().setAttribute("aria-label", n + " " + plural(n, "місце", "місця", "місць") + (off ? ", з них " + off + " " + plural(off, "пункт", "пункти", "пунктів") + " незламності" : "") + " — наблизити");
    if (HOVER) mk.bindTooltip(clusterBrief(g), { className: "map-tip", direction: "top", offset: [0, -size / 2] });
  }
  // Підказка при наведенні: коротко про це місце; повна картка — після кліку
  var HOVER = window.matchMedia && matchMedia("(hover: hover)").matches;
  function brief(p) {
    return '<b>' + esc(p.name) + "</b><br>" + esc(p.osm ? p.type : p.type || KINDS[p.kind].label) + (p.district ? " · " + esc(p.district) + " р-н" : "") +
      "<br>" + (p.allday ? "Цілодобово" : esc(p.hours || "Години роботи невідомі")) + (p.osm ? "<br>Генератор не перевірено" : "");
  }
  function clusterBrief(g) {   // райони відомі лише для офіційних пунктів
    var by = {}, off = 0; g.forEach(function (p) { if (!p.osm) { off++; if (p.district) by[p.district] = (by[p.district] || 0) + 1; } });
    var top = Object.keys(by).sort(function (a, b) { return by[b] - by[a]; }).slice(0, 2).map(function (k) { return esc(k) + " р-н — " + by[k]; });
    return "<b>" + g.length + " " + plural(g.length, "місце", "місця", "місць") + "</b><br>Пунктів незламності: " + off + (top.length ? "<br>" + top.join(", ") : "") + "<br>Натисніть, щоб наблизити";
  }
  function dot(p) {
    var o = p.osm ? { radius: 3.6, stroke: false, fillColor: "#E8E6DF", fillOpacity: 0.7 }
                   : { radius: 5, color: "#1B1C20", weight: 1.2, fillColor: "#D4F34A", fillOpacity: 0.95 };
    var c = L.circleMarker([p.lat, p.lon], o).bindPopup(popup(p)).addTo(layer);
    if (HOVER) c.bindTooltip(brief(p), { className: "map-tip", direction: "top", offset: [0, -6] });
  }
  function render() {
    var v = visible();
    layer.clearLayers();
    // Непевні (сірі) малюємо першими, щоб офіційні (лаймові) лягали зверху
    groups(v.extra.concat(v.official)).forEach(function (g) {
      if (g.length > 1) cluster(g);
      else dot(g[0]);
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
      var dot = "";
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
    $("map-me").disabled = false;   // до цього натискання нічого б не дало
    $("map-me").addEventListener("click", function () {
      $("map-side").classList.add("on");
      $("map-hint").textContent = "Ваше місцеперебування використовується лише у вашому браузері й нікуди не надсилається.";
      setTimeout(function () { map.invalidateSize(); }, 0);   // збоку з'явився список найближчих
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

  // Чому карта могла «зависнути» на «Завантажуємо карту…»: Promise.all чекав і Leaflet, і перелік
  // місць без жодного обмеження в часі. На ледь живому зв'язку (а під час відключень він саме такий)
  // запит не падає й не завершується — і напис висів назавжди. Тепер через 8 с показуємо простий
  // список адрес із тих самих даних; якщо Leaflet усе ж довантажиться — карта з'явиться замість списку.
  var MAP_WAIT_MS = 8000, data = null, mapReady = false, listShown = false;

  function fallbackList() {
    if (mapReady || listShown || !data) return;
    listShown = true;
    var list = (data.places || []).slice().sort(function (a, b) {
      return (a.district || "").localeCompare(b.district || "", "uk") || (a.address || "").localeCompare(b.address || "", "uk");
    });
    var n = list.length, SHOW = 40;
    var row = function (p) {
      return '<li><b>' + esc(p.name) + '</b><span>' + esc([p.district ? p.district + " р-н" : "", p.address].filter(Boolean).join(", ")) + '</span>' +
        '<span class="muted small">' + (p.allday ? "Цілодобово" : esc(p.hours || "За графіком")) + ' · <a href="' + route(p) + '" target="_blank" rel="noopener">маршрут</a></span></li>';
    };
    var box = document.createElement("div");
    box.className = "map-list"; box.id = "map-list";
    box.innerHTML = '<p class="map-list-h">Карта не завантажилась, тож ось список пунктів незламності.</p>' +
      '<ul>' + list.slice(0, SHOW).map(row).join("") + '</ul>' +
      (n > SHOW ? '<button type="button" class="btn-ghost" id="map-list-more">Показати всі ' + n + '</button>' : "");
    $("map").hidden = true;
    var tools = document.querySelector("#charge .map-tools"); if (tools) tools.hidden = true;   // фільтри — лише для карти
    $("map").parentNode.insertBefore(box, $("map"));
    $("map-count").textContent = n + " " + plural(n, "пункт незламності", "пункти незламності", "пунктів незламності") + " · список без карти";
    var more = $("map-list-more");
    if (more) more.onclick = function () { box.querySelector("ul").innerHTML = list.map(row).join(""); more.remove(); };
  }

  function init() {
    loadCss("vendor/leaflet/leaflet.css");
    var started = Date.now(), placesP = loadPlaces();   // один запит на обидва шляхи
    var timer = setTimeout(function () {
      if (mapReady) return;
      if (data) fallbackList();
      else $("map-count").textContent = "Карта довго завантажується — покажемо список, щойно прийдуть адреси…";
    }, MAP_WAIT_MS);
    placesP.then(function (d) {
      data = d;
      if (!mapReady && Date.now() - started >= MAP_WAIT_MS) fallbackList();
    }).catch(function (err) {
      console.error(err);
      clearTimeout(timer);
      $("map-count").textContent = "Не вдалося завантажити пункти незламності. Перевірте зв'язок і оновіть сторінку.";
    });
    Promise.all([loadScript("vendor/leaflet/leaflet.js"), placesP]).then(function (res) {
      var d = res[1];
      clearTimeout(timer);
      mapReady = true;
      if (listShown) { var l = $("map-list"); if (l) l.remove(); $("map").hidden = false; var tl = document.querySelector("#charge .map-tools"); if (tl) tl.hidden = false; }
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
      map.on("zoomend", function () { render(); });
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
      clearTimeout(timer);
      // Leaflet не завантажився (часто миттєво, ще до адрес) — чекаємо адреси й показуємо список
      placesP.then(function (d) { data = d; fallbackList(); },
                   function () { $("map-count").textContent = "Не вдалося завантажити карту."; });
    });
  }

  var target = $("map");   // у згорнутому розділі карти немає на екрані — вантажимо, щойно його відкрили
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

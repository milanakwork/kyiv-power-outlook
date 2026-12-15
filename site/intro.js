/* Заставка: логотип з'являється посередині → спалахує «вогник» → логотип летить
   на своє місце в шапці, а сайт проявляється.

   Чому Web Animations API, а не CSS-переходи + setTimeout: усі кроки плануються
   одразу на одній шкалі часу й анімують лише transform/opacity. Браузер віддає їх
   композитору, тож поки головний потік зайнятий (дані, карта), рух не смикається
   і жоден крок не запізнюється.

   Шкала (мс), пропорції 3 : 2 : 4 — поява, пауза, переліт:
     0–540     логотип проявляється й трохи збільшується
     300–660   «вогник» спалахує
     360–720   напис проявляється
     900–1620  логотип летить у шапку, напис і фон гаснуть, сайт проявляється */
(function () {
  "use strict";
  var root = document.documentElement;
  if (!root.classList.contains("intro-on")) return;
  var intro = document.getElementById("intro");
  var mark = document.getElementById("intro-mark");
  var logo = mark.querySelector("svg");
  var dot = mark.querySelector(".intro-dot");
  var word = intro.querySelector(".intro-word");
  var bg = intro.querySelector(".intro-bg");
  var page = document.querySelector(".page");
  var finished = false;

  var OUT = "cubic-bezier(.22, 1, .36, 1)";     // м'яке гальмування
  var MOVE = "cubic-bezier(.65, 0, .35, 1)";    // рівний розгін і гальмування
  function at(delay, duration, easing, fill) {
    return { delay: delay, duration: duration, easing: easing || OUT, fill: fill || "both" };
  }

  function done() {
    if (finished) return;
    finished = true;
    root.classList.remove("intro-on");
    page.getAnimations().forEach(function (a) { a.cancel(); });
    intro.remove();
  }

  function start() {
    if (!mark.animate) { done(); return; }
    var target = document.querySelector(".brand svg");
    var flight = "none";
    if (target) {
      var a = mark.getBoundingClientRect(), b = target.getBoundingClientRect();
      var dx = (b.left + b.width / 2) - (a.left + a.width / 2);
      var dy = (b.top + b.height / 2) - (a.top + a.height / 2);
      flight = "translate(" + dx + "px," + dy + "px) scale(" + (b.width / a.width) + ")";
    }

    // поява
    logo.animate([{ opacity: 0, transform: "scale(.84)" }, { opacity: 1, transform: "scale(1)" }], at(0, 540));
    dot.animate([{ transform: "scale(0)" }, { transform: "scale(1.3)", offset: 0.6 }, { transform: "scale(1)" }], at(300, 360));
    word.animate([{ opacity: 0, transform: "translateY(8px)" }, { opacity: 1, transform: "none" }], at(360, 360));

    // переліт (fill forwards: до старту не перекривати появу)
    word.animate([{ opacity: 1 }, { opacity: 0 }], at(900, 240, "ease-in", "forwards"));
    var fly = mark.animate([{ transform: "none" }, { transform: flight }], at(900, 720, MOVE, "forwards"));
    bg.animate([{ opacity: 1 }, { opacity: 0 }], at(1080, 540, "ease-out", "forwards"));
    page.animate([{ opacity: 0 }, { opacity: 1 }], at(1080, 540, "ease-out", "forwards"));

    fly.finished.then(done, done);
  }

  // Два кадри: дати браузеру розкласти сторінку, щоб правильно виміряти шапку
  requestAnimationFrame(function () { requestAnimationFrame(start); });
  setTimeout(done, 3000);  // запобіжник
})();

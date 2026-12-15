/* Заставка: логотип посередині → «вогник» спалахує → логотип летить у шапку,
   фон розчиняється, відкривається сайт. Без JS заставку прибирає сама CSS-анімація. */
(function () {
  "use strict";
  var root = document.documentElement;
  if (!root.classList.contains("intro-on")) return;
  var intro = document.getElementById("intro"), mark = document.getElementById("intro-mark");
  var target = document.querySelector(".brand svg");

  function done() {
    root.classList.remove("intro-on", "intro-leaving");
    intro.remove();
  }

  setTimeout(function () {
    if (target) {
      // FLIP: обчислюємо, куди й наскільки зменшити логотип, щоб він «сів» на місце в шапці
      var a = mark.getBoundingClientRect(), b = target.getBoundingClientRect();
      var dx = (b.left + b.width / 2) - (a.left + a.width / 2);
      var dy = (b.top + b.height / 2) - (a.top + a.height / 2);
      mark.style.transform = "translate(" + dx + "px," + dy + "px) scale(" + (b.width / a.width) + ")";
    }
    intro.classList.add("leave");
    root.classList.add("intro-leaving");  // сайт проявляється, поки логотип летить
    setTimeout(done, 700);
  }, 1300);
  setTimeout(function () { if (document.body.contains(intro)) done(); }, 3000);  // запобіжник
})();

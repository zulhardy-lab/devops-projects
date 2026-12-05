// Incident countdown. Display only: the server decides whether an answer was in time. The page's clock is
// corrected by the difference between the server's time (data-now) and this browser's at load.
(function () {
  "use strict";
  var clock = document.querySelector(".incident-clock[data-deadline]");
  if (!clock) return;
  var deadline = Date.parse(clock.getAttribute("data-deadline"));
  var skew = Date.parse(clock.getAttribute("data-now")) - Date.now();
  if (isNaN(deadline) || isNaN(skew)) return;
  var reloaded = false;

  function pad(n) { return (n < 10 ? "0" : "") + n; }

  function tick() {
    var left = Math.max(0, Math.floor((deadline - (Date.now() + skew)) / 1000));
    clock.textContent = pad(Math.floor(left / 60)) + ":" + pad(left % 60);
    clock.classList.toggle("is-low", left <= 60);
    var input = document.querySelector("#ltq-form input[name=answer]");
    if (input && input.disabled) { clock.classList.add("is-over"); return; }  // finished: stop counting
    if (left === 0) {
      clock.classList.add("is-over");
      if (!reloaded) { reloaded = true; setTimeout(function () { window.location.reload(); }, 1500); }
      return;
    }
    setTimeout(tick, 250);
  }
  tick();
})();

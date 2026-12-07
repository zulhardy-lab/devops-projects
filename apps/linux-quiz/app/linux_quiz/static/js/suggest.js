// Feedback form: send it without leaving the question. Without JavaScript it posts normally.
(function () {
  "use strict";
  var form = document.getElementById("suggest-form");
  if (!form || !window.fetch) return;
  var box = document.getElementById("suggest");
  var message = form.querySelector("textarea");
  var sum = form.querySelector("input[name=sum]");
  var button = form.querySelector("button[type=submit]");
  var error = document.getElementById("suggest-error");
  var draftKey = "ltq-suggestion:" + form.getAttribute("data-slug");

  // An incident reloads the page when its time runs out; keep what was typed. Storage may be blocked.
  function draft(value) {
    try {
      if (value === undefined) return window.sessionStorage.getItem(draftKey);
      if (value) window.sessionStorage.setItem(draftKey, value);
      else window.sessionStorage.removeItem(draftKey);
    } catch (e) { return null; }
  }

  var kept = draft();
  if (kept && !message.value) {
    message.value = kept;
    box.open = true;
  }
  message.addEventListener("input", function () { draft(message.value); });

  function thank() {
    var done = document.createElement("div");
    done.className = "card-ltq suggest-card text-green";
    done.setAttribute("role", "status");
    done.textContent = "Thanks, your feedback was sent.";
    draft("");
    form.replaceWith(done);
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    button.disabled = true;
    error.textContent = "";
    fetch(form.getAttribute("action"), { method: "POST", body: new FormData(form), credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (response) {
        if (response.status === 429) {
          error.textContent = "Too much feedback in a short time. Please try again later.";
          return;
        }
        return response.json().then(function (data) {
          if (response.ok) return thank();
          error.textContent = data.error;
          document.getElementById("suggest-sum-question").textContent = data.sum_question;
          sum.value = "";
        });
      })
      .catch(function () { error.textContent = "Couldn't send it. Reload the page and try again."; })
      .then(function () { button.disabled = false; });
  });
})();

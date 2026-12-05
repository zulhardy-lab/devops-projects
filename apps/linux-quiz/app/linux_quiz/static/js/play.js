// Question page: post the form with fetch and swap in the server-rendered feedback. Without JavaScript the
// same form posts normally and the server redirects back to the page.
(function () {
  "use strict";
  var form = document.getElementById("ltq-form");
  if (!form || !window.fetch) return;
  var input = form.querySelector("input[name=answer]");

  function live() { return document.getElementById("ltq-live"); }

  function showError(message) {
    var box = document.getElementById("ltq-error");
    if (!box) return;
    box.textContent = message;
    box.hidden = false;
  }

  form.addEventListener("submit", function (event) {
    var button = event.submitter;
    var action = (button && button.getAttribute("formaction")) || form.getAttribute("action");
    event.preventDefault();
    var body = new FormData(form);
    form.classList.add("is-busy");
    fetch(action, { method: "POST", body: body, credentials: "same-origin", headers: { "Accept": "application/json" } })
      .then(function (response) {
        return response.json().catch(function () { return {}; }).then(function (data) {
          return { ok: response.ok, status: response.status, data: data };
        });
      })
      .then(function (result) {
        if (!result.ok) {
          showError(result.data.error || "Something went wrong. Reload the page and try again.");
          if (input && !input.disabled) input.focus();
          return;
        }
        live().innerHTML = result.data.feedback_html;
        if (result.data.status !== "open") {
          if (input) input.disabled = true;
          var next = live().querySelector(".result-card a");
          if (next) next.focus();
        } else if (input) {
          input.focus();
          input.select();
        }
      })
      .catch(function () { showError("Network error. Check your connection and try again."); })
      .then(function () { form.classList.remove("is-busy"); });
  });
})();

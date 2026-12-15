/* Re-requests the page as the form changes and swaps in the results.
 * No date logic here on purpose: the server does all of it (scheduler/convert.py).
 */
(function () {
  "use strict";

  var form = document.getElementById("sched-form");
  var latest = 0;

  document.getElementById("sched-submit").hidden = true;

  function currentUrl() {
    return form.action + "?" + new URLSearchParams(new FormData(form));
  }

  function refresh() {
    // A half-typed date or time is empty; wait for the rest of it.
    if (!form.checkValidity()) return;
    var url = currentUrl();
    var request = ++latest;

    fetch(url, { credentials: "same-origin" })
      .then(function (response) { return response.text(); })
      .then(function (html) {
        if (request !== latest) return; // a newer change is already on its way
        var fresh = new DOMParser()
          .parseFromString(html, "text/html")
          .getElementById("sched-results");
        // No results block means a login page or an error: show it properly.
        if (!fresh) { window.location.assign(url); return; }
        document.getElementById("sched-results").replaceChildren(
          ...Array.from(fresh.childNodes)
        );
        history.replaceState(null, "", url);
      })
      .catch(function () {
        if (request === latest) window.location.assign(url);
      });
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    refresh();
  });

  // On document, because the "happens twice" choice sits outside the form element.
  document.addEventListener("change", function (event) {
    if (event.target.form !== form) return;
    // A new date, time or zone starts again from the first occurrence.
    if (["date", "time", "zone"].includes(event.target.name)) {
      document.querySelectorAll('input[name="second"]').forEach(function (radio) {
        radio.checked = radio.value === "0";
      });
    }
    refresh();
  });

  document.addEventListener("click", function (event) {
    if (event.target.id !== "sched-copy") return;
    var button = event.target;
    var text = document.getElementById("sched-invite-text");

    function done(message) {
      button.textContent = message;
      setTimeout(function () { button.textContent = "Copy"; }, 1800);
    }

    function selectInstead() {
      window.getSelection().selectAllChildren(text);
      done("Selected: press ⌘C or Ctrl+C");
    }

    if (!navigator.clipboard) { selectInstead(); return; }
    navigator.clipboard.writeText(text.textContent).then(
      function () { done("Copied"); },
      selectInstead
    );
  });
})();

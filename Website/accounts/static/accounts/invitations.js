// The Copy button beside each message. Without clipboard access it selects the text instead.
document.addEventListener("click", function (event) {
  if (!event.target.matches("[data-copy]")) return;
  var button = event.target;
  var box = button.parentElement.querySelector("textarea");
  function say(text) {
    button.textContent = text;
    setTimeout(function () { button.textContent = "Copy"; }, 1800);
  }
  function selectInstead() { box.focus(); box.select(); say("Selected"); }
  if (!navigator.clipboard) { selectInstead(); return; }
  navigator.clipboard.writeText(box.value).then(function () { say("Copied"); }, selectInstead);
});

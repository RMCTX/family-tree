
(function () {
  const input = document.getElementById("q");
  const buttons = document.querySelectorAll("[data-side]");
  const items = Array.from(document.querySelectorAll("[data-name]"));
  const empty = document.getElementById("no-results");
  let side = "all";
  function norm(s) { return (s || "").toLowerCase(); }
  function apply() {
    const q = norm(input && input.value);
    let shown = 0;
    items.forEach(function (li) {
      const nameOk = !q || norm(li.getAttribute("data-name")).indexOf(q) !== -1
        || norm(li.getAttribute("data-aka")).indexOf(q) !== -1;
      const sides = (li.getAttribute("data-sides") || "");
      const sideOk = side === "all" || sides.indexOf(side) !== -1;
      const on = nameOk && sideOk;
      li.hidden = !on;
      if (on) shown += 1;
    });
    document.querySelectorAll("[data-letter-group]").forEach(function (group) {
      const any = Array.from(group.querySelectorAll("[data-name]")).some(function (li) { return !li.hidden; });
      group.hidden = !any;
    });
    if (empty) empty.hidden = shown !== 0;
  }
  if (input) input.addEventListener("input", apply);
  buttons.forEach(function (btn) {
    btn.addEventListener("click", function () {
      side = btn.getAttribute("data-side");
      buttons.forEach(function (b) { b.setAttribute("aria-pressed", b === btn ? "true" : "false"); });
      apply();
    });
  });
})();

(function () {
  var form = document.getElementById("claim-form");
  if (!form) return;
  var status = document.getElementById("claim-status");
  var plant = document.getElementById("cf-plant");
  var m = /[?&]plant=([a-z0-9-]+)/.exec(location.search);
  if (m && plant) plant.value = m[1];

  function show(msg, isErr) {
    status.hidden = false;
    status.textContent = msg;
    status.className = "claim-status" + (isErr ? " err" : " ok");
    status.focus && status.setAttribute("tabindex", "-1");
    status.focus && status.focus();
  }
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    var btn = form.querySelector("button[type=submit]");
    var data = {};
    new FormData(form).forEach(function (v, k) { data[k] = v; });
    if (!data.plant) return show("Choose the listing you are asking about.", true);
    if (!data.name || !data.email) return show("Enter your name and business email.", true);
    if (data.change_type !== "remove" && !data.details) return show("Tell us what should change.", true);
    btn.disabled = true;
    btn.textContent = "Sending…";
    fetch(form.action, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) })
      .then(function (r) { return r.json().catch(function () { return { ok: false }; }); })
      .then(function (d) {
        if (d && d.ok) {
          form.querySelectorAll("input, select, textarea, button").forEach(function (el) { el.disabled = true; });
          btn.textContent = "Sent";
          show(d.message || "Thanks. We received your request.", false);
        } else {
          btn.disabled = false;
          btn.textContent = "Send request";
          show((d && d.error) || "Something went wrong. Email partners@opencopack.com instead.", true);
        }
      })
      .catch(function () {
        btn.disabled = false;
        btn.textContent = "Send request";
        show("We couldn't reach the server. Try again, or email partners@opencopack.com.", true);
      })
      .finally(function () { if (window.turnstile) try { window.turnstile.reset(); } catch (x) {} });
  });
})();

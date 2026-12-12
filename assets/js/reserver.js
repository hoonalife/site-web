/* hoona v7 : module de réservation du séjour immersif (reserver-sejour.html).
   Aucune dépendance. Sans JavaScript, le formulaire reste un formulaire : dates et chambres en boutons radio,
   participants en champ numérique, envoi natif vers l'adresse `action`. */
(function () {
  "use strict";
  var form = document.querySelector("form[data-rsv]");
  if (!form) return;

  var started = Date.now();
  var DEPOSIT = parseInt(form.getAttribute("data-deposit"), 10) || 100;
  var MAX = parseInt(form.getAttribute("data-max-people"), 10) || 8;
  var people = form.querySelector("#rsv-personnes");
  var status = form.querySelector("[data-status]");
  var submit = form.querySelector("[data-submit]");
  var recap = {};
  [].forEach.call(form.querySelectorAll("[data-recap]"), function (el) { recap[el.getAttribute("data-recap")] = el; });
  var hidden = {};
  [].forEach.call(form.querySelectorAll("[data-h]"), function (el) { hidden[el.getAttribute("data-h")] = el; });

  /* Textes et formats par langue : window.HOONA_I18N (clés rsv_*), repli sur le français */
  var T = window.HOONA_I18N || {};
  var LOCALE = { fr: "fr-BE", nl: "nl-BE", en: "en-GB" }[T.lang] || "fr-BE";
  var FR = {
    choose: "à choisir", person: "personne", people: "personnes",
    dep_room: "Acompte de {pct} % à la réservation : {deposit}. Solde de {balance} avant le séjour.",
    full_room: "Montant à régler à la réservation : {total}, par le lien de paiement envoyé après confirmation.",
    dep_idle: "Un acompte de {pct} % confirme la réservation. Le solde se règle avant le séjour.",
    full_idle: "Le séjour se règle en une fois, par le lien de paiement envoyé après confirmation.",
    err_stay: "Choisissez une date de séjour.", err_room: "Choisissez une chambre.",
    err_email: "Vérifiez l'adresse e-mail.", err_terms: "Merci de confirmer avoir lu les conditions.",
    err_required: "Ce champ est nécessaire.", sending: "Envoi en cours…",
    fail: "L'envoi n'a pas abouti. Réessayez, ou écrivez-nous à hello@hoona.life."
  };
  function tx(key, vars) {
    var s = T["rsv_" + key] || FR[key] || "";
    return s.replace(/\{(\w+)\}/g, function (m, k) { return vars && vars[k] !== undefined ? vars[k] : m; });
  }
  var nf = null;
  /* En français, le site écrit « 2.950 € » partout : on garde ce format ; NL et EN suivent leur locale. */
  if (LOCALE !== "fr-BE") { try { nf = new Intl.NumberFormat(LOCALE, { style: "currency", currency: "EUR", maximumFractionDigits: 0 }); } catch (e) {} }
  function eur(n) { return nf ? nf.format(n) : String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ".") + " €"; }
  function count() { return Math.min(MAX, Math.max(1, parseInt(people.value, 10) || 1)); }
  function checked(name) { return form.querySelector('input[name="' + name + '"]:checked'); }
  function setError(key, msg) {
    var el = form.querySelector('[data-err="' + key + '"]') || document.getElementById("rsv-" + key + "-err");
    if (el) el.textContent = msg || "";
  }

  /* ---------- Dates : une date passée disparaît, la date demandée dans l'URL est présélectionnée ---------- */
  var todayISO = new Date().toISOString().slice(0, 10);
  var dates = [].slice.call(form.querySelectorAll(".rsv__date"));
  dates = dates.filter(function (l) {
    if (l.getAttribute("data-start") < todayISO) { l.parentNode.removeChild(l); return false; }
    return true;
  });
  var none = form.querySelector("[data-none]");
  if (none && !dates.length) none.hidden = false;
  var wanted = new URLSearchParams(window.location.search).get("sejour");
  if (wanted) {
    var r = form.querySelector('input[name="sejour"][value="' + wanted.replace(/[^0-9-]/g, "") + '"]');
    if (r && !r.disabled) r.checked = true;
  }

  /* ---------- Participants ---------- */
  [].forEach.call(form.querySelectorAll("[data-step]"), function (b) {
    b.addEventListener("click", function () {
      people.value = Math.min(MAX, Math.max(1, count() + parseInt(b.getAttribute("data-step"), 10)));
      update();
    });
  });

  /* ---------- Chambres : la chambre partagée demande deux participants ---------- */
  function rooms() {
    var n = count();
    [].forEach.call(form.querySelectorAll(".rsv__room[data-min-people]"), function (room) {
      var min = parseInt(room.getAttribute("data-min-people"), 10);
      var input = room.querySelector("input");
      var off = n < min;
      room.classList.toggle("is-off", off);
      input.disabled = off;
      if (off && input.checked) input.checked = false;
    });
  }

  /* ---------- Récapitulatif et champs transmis ---------- */
  function update() {
    rooms();
    var n = count();
    var stay = checked("sejour");
    var room = checked("chambre");
    var unit = room ? parseInt(room.getAttribute("data-price"), 10) : 0;
    var total = unit * n;
    var deposit = Math.round(total * DEPOSIT / 100);

    recap.sejour.textContent = stay ? stay.getAttribute("data-label") : tx("choose");
    recap.personnes.textContent = n + " " + tx(n > 1 ? "people" : "person");
    recap.chambre.textContent = room ? room.getAttribute("data-label") : tx("choose");
    recap.unit.textContent = room ? eur(unit) : "·";
    recap.total.textContent = room ? eur(total) : "·";
    recap.deposit.textContent = room
      ? (DEPOSIT < 100
          ? tx("dep_room", { pct: DEPOSIT, deposit: eur(deposit), balance: eur(total - deposit) })
          : tx("full_room", { total: eur(total) }))
      : tx(DEPOSIT < 100 ? "dep_idle" : "full_idle", { pct: DEPOSIT });

    hidden.sejour_libelle.value = stay ? stay.getAttribute("data-label") : "";
    hidden.chambre_libelle.value = room ? room.getAttribute("data-label") : "";
    hidden.prix_par_personne.value = room ? unit : "";
    hidden.total.value = room ? total : "";
    hidden.acompte.value = room ? deposit : "";
    hidden.solde.value = room ? total - deposit : "";
    if (stay) setError("sejour", "");
    if (room) setError("chambre", "");
  }
  form.addEventListener("change", update);
  people.addEventListener("input", update);

  /* ---------- Origine de la visite, pour relier la demande à la campagne ---------- */
  var q = new URLSearchParams(window.location.search);
  ["utm_source", "utm_medium", "utm_campaign", "utm_content", "gclid", "fbclid"].forEach(function (k) {
    var v = q.get(k);
    if (v && hidden[k]) hidden[k].value = v.slice(0, 200);
  });
  if (hidden.page) hidden.page.value = window.location.pathname + (document.referrer ? " ← " + document.referrer.slice(0, 200) : "");

  /* ---------- Envoi ---------- */
  function validate() {
    var ok = true, first = null;
    if (!checked("sejour")) { setError("sejour", tx("err_stay")); ok = false; first = form.querySelector(".rsv__dates"); }
    if (!checked("chambre")) { setError("chambre", tx("err_room")); ok = false; first = first || form.querySelector(".rsv__rooms"); }
    [].forEach.call(form.querySelectorAll(".field[required], #rsv-cg"), function (f) {
      var bad = !f.checkValidity();
      f.setAttribute("aria-invalid", String(bad));
      setError(f.id.replace(/^rsv-/, ""), bad
        ? (f.type === "email" ? tx("err_email") : f.type === "checkbox" ? tx("err_terms") : tx("err_required"))
        : "");
      if (bad) { ok = false; first = first || f; }
    });
    if (first) (first.focus ? first : first.querySelector("input")).focus({ preventScroll: false });
    return ok;
  }

  function thanks() {
    var stay = checked("sejour"), room = checked("chambre");
    var p = new URLSearchParams();
    if (stay) p.set("sejour", stay.value);
    if (room) p.set("chambre", room.value);
    p.set("personnes", count());
    if (hidden.acompte.value) p.set("acompte", hidden.acompte.value);
    return form.getAttribute("action") + "?" + p.toString();
  }

  form.addEventListener("submit", function (e) {
    if (!validate()) { e.preventDefault(); return; }
    update();
    var endpoint = form.getAttribute("data-endpoint");
    var local = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(window.location.hostname) || window.location.protocol === "file:";
    if (!endpoint && !local) return; /* envoi natif : l'hébergeur (Netlify Forms) reçoit le POST puis redirige vers `action` */
    e.preventDefault();
    submit.disabled = true; submit.setAttribute("data-state", "loading");
    status.textContent = tx("sending");
    var done = function () { window.location.href = thanks(); };
    var fail = function () {
      submit.disabled = false; submit.removeAttribute("data-state");
      status.setAttribute("data-state", "error");
      status.textContent = tx("fail");
    };
    if (!endpoint) { window.setTimeout(done, 500); return; } /* aperçu local : aucun envoi */
    var fd = new FormData(form); fd.set("ms", String(Date.now() - started));
    fetch(endpoint, { method: "POST", body: fd, headers: { "Accept": "application/json" }, credentials: "same-origin" })
      .then(function (r) { return r.json().then(function (j) { if (r.ok && j && j.ok) done(); else fail(); }); })
      .catch(fail);
  });

  update();
})();

// advisor_demo_form.js — Advisors landing "Request a demo" form.
// Hand-written. SOURCE = this file in the repo root; advisor.py copies it to web/
// on every run (web/ is git-ignored). A GET mailto: form drops firm/name and turns
// spaces into plus signs, so submit builds one encodeURIComponent mailto instead.
(function (root) {
  var SUBJECT = "AlphaQuery for Advisors demo request";

  function aqDemoMailto(recipient, firm, name, note) {
    var to = String(recipient || "").split("?")[0];
    var body = "Firm: " + String(firm || "").trim() + "\r\n" +
               "Name: " + String(name || "").trim() + "\r\n\r\n" +
               "What should the demo cover?\r\n" +
               String(note || "").trim().replace(/\r?\n/g, "\r\n");
    return to +
      "?subject=" + encodeURIComponent(SUBJECT) +
      "&body=" + encodeURIComponent(body);
  }

  root.aqDemoMailto = aqDemoMailto;

  var doc = root.document;
  if (!doc || !doc.querySelectorAll) return;
  var forms = doc.querySelectorAll('form[action^="mailto:"]');
  for (var i = 0; i < forms.length; i++) {
    (function (form) {
      var firm = form.querySelector("#rq-firm");
      var name = form.querySelector("#rq-name");
      var note = form.querySelector("#rq-note");
      if (!firm || !name || !note) return;
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        root.location.href = aqDemoMailto(
          form.getAttribute("action"), firm.value, name.value, note.value);
      });
    })(forms[i]);
  }
})(typeof window !== "undefined" ? window : globalThis);

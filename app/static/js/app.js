"use strict";
/* Small helpers only. The pages still work without this file; the server checks everything again. */
(function () {
  document.documentElement.classList.add("js");

  // 1. Menu button on small screens
  var toggle = document.getElementById("nav-toggle");
  var nav = document.getElementById("site-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = nav.classList.toggle("open");
      toggle.setAttribute("aria-expanded", String(open));
    });
  }

  // 2. Upload form: check the file before sending, show a preview, stop double clicks
  var form = document.getElementById("upload-form");
  if (!form) { return; }
  var input = form.querySelector('input[type="file"]');
  var button = form.querySelector('button[type="submit"]');
  var message = document.getElementById("upload-message");
  var preview = document.getElementById("upload-preview");
  var maxBytes = Number(form.dataset.maxBytes);
  var okTypes = ["image/png", "image/jpeg", "image/tiff", "application/pdf"];
  var previewUrl = null;

  function say(text, isError) {
    message.textContent = text;
    message.className = isError ? "alert alert-error" : "hint";
  }
  function clearPreview() {
    if (previewUrl) { URL.revokeObjectURL(previewUrl); previewUrl = null; }
    preview.hidden = true;
    preview.removeAttribute("src");
  }

  input.addEventListener("change", function () {
    clearPreview();
    var file = input.files[0];
    if (!file) { say("", false); return; }
    var goodName = /\.(png|jpe?g|tiff?|pdf)$/i.test(file.name);
    if (!goodName && okTypes.indexOf(file.type) === -1) {
      input.value = ""; say("Please choose a PNG, JPEG, TIFF or PDF file.", true); return;
    }
    if (file.size > maxBytes) {
      input.value = ""; say("That file is larger than " + Math.round(maxBytes / 1048576) + " MB.", true); return;
    }
    var isPdf = file.type === "application/pdf" || /\.pdf$/i.test(file.name);
    say(file.name + " (" + Math.max(1, Math.round(file.size / 1024)) + " KB) is ready to upload." +
        (isPdf ? " PDFs with many pages can take longer to read." : ""), false);
    if (file.type === "image/png" || file.type === "image/jpeg") {
      previewUrl = URL.createObjectURL(file);
      preview.src = previewUrl;
      preview.hidden = false;
    }
  });

  form.addEventListener("submit", function () {
    button.disabled = true;
    button.textContent = "Uploading and reading text, please wait...";
    form.setAttribute("aria-busy", "true");
  });
  window.addEventListener("pageshow", function (event) {   // coming back with the Back button
    if (event.persisted) { button.disabled = false; button.textContent = button.dataset.label; form.removeAttribute("aria-busy"); }
  });
})();
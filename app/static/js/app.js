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

  // 2. Login form: show/hide password, spinner while the page is submitted
  var login = document.getElementById("login-form");
  if (login) {
    var pwInput = document.getElementById("password");
    var pwBtn = login.querySelector(".pw-toggle");
    if (pwInput && pwBtn) {
      pwBtn.addEventListener("click", function () {
        var show = pwInput.type === "password";
        pwInput.type = show ? "text" : "password";
        pwBtn.setAttribute("aria-pressed", String(show));
        pwBtn.setAttribute("aria-label", show ? "Hide password" : "Show password");
        pwInput.focus();
      });
    }
    var lbtn = login.querySelector(".login-btn");
    var spin = lbtn ? lbtn.querySelector(".login-spinner") : null;
    var ltxt = lbtn ? lbtn.querySelector("span") : null;

    if (lbtn && spin && ltxt) {
      login.addEventListener("submit", function () {
        if (pwInput) { pwInput.type = "password"; }
        lbtn.disabled = true;
        spin.hidden = false;
        ltxt.textContent = "Signing in\\u2026";
      });

      window.addEventListener("pageshow", function (e) {
        if (e.persisted) {
          lbtn.disabled = false;
          spin.hidden = true;
          ltxt.textContent = lbtn.dataset.label || "Log in";
          if (pwInput) { pwInput.type = "password"; }
          if (pwBtn) {
            pwBtn.setAttribute("aria-pressed", "false");
            pwBtn.setAttribute("aria-label", "Show password");
          }
        }
      });
    }
  }

  // 3. Single-document upload
  var form = document.getElementById("upload-form");

  if (form) {
    var input = form.querySelector('input[type="file"]');
    var button = form.querySelector('button[type="submit"]');
    var message = document.getElementById("upload-message");
    var preview = document.getElementById("upload-preview");
    var maxBytes = Number(form.dataset.maxBytes);
    var okTypes = ["image/png", "image/jpeg", "image/tiff", "application/pdf"];
    var previewUrl = null;

    function say(text, isError) {
      if (!message) return;
      message.textContent = text;
      message.className = isError ? "alert alert-error" : "hint";
    }

    function clearPreview() {
      if (previewUrl) {
        URL.revokeObjectURL(previewUrl);
        previewUrl = null;
      }
      if (preview) {
        preview.hidden = true;
        preview.removeAttribute("src");
      }
    }

    if (input) {
      input.addEventListener("change", function () {
        clearPreview();
        var file = input.files[0];

        if (!file) {
          say("", false);
          return;
        }

        var goodName = /\.(png|jpe?g|tiff?|pdf)$/i.test(file.name);

        if (!goodName && okTypes.indexOf(file.type) === -1) {
          input.value = "";
          say("Please choose a PNG, JPEG, TIFF or PDF file.", true);
          return;
        }

        if (file.size > maxBytes) {
          input.value = "";
          say("That file exceeds the individual upload limit of " +
              (maxBytes / 1048576).toFixed(0) + " MiB.", true);
          return;
        }

        var isPdf = file.type === "application/pdf" || /\.pdf$/i.test(file.name);

        say(file.name + " (" + Math.max(1, Math.round(file.size / 1024)) +
            " KB) is ready to upload." +
            (isPdf ? " PDFs with many pages can take longer to read." : ""), false);

        if (preview && (file.type === "image/png" || file.type === "image/jpeg")) {
          previewUrl = URL.createObjectURL(file);
          preview.src = previewUrl;
          preview.hidden = false;
        }
      });
    }

    if (button) {
      form.addEventListener("submit", function () {
        button.disabled = true;
        button.textContent = "Uploading and reading text, please wait...";
        form.setAttribute("aria-busy", "true");
      });

      window.addEventListener("pageshow", function (event) {
        if (event.persisted) {
          button.disabled = false;
          button.textContent = button.dataset.label || "Upload and Process Document";
          form.removeAttribute("aria-busy");
        }
      });
    }
  }

  // 4. Batch upload: selection preview and client-side limit checks
  var batchForm = document.getElementById("batch-upload-form");

  if (batchForm) {
    var filesInput = document.getElementById("batch-scans");
    var folderInput = document.getElementById("batch-folder-scans");
    var summary = document.getElementById("batch-selection-summary");
    var fileList = document.getElementById("batch-file-list");
    var batchMessage = document.getElementById("batch-upload-message");
    var batchButton = batchForm.querySelector('button[type="submit"]');

    var maxFiles = Number(batchForm.dataset.maxFiles);
    var maxFileBytes = Number(batchForm.dataset.maxFileBytes);
    var maxTotalBytes = Number(batchForm.dataset.maxTotalBytes);

    var acceptedExtensions = /\.(png|jpe?g|tiff?|pdf)$/i;
    var acceptedTypes = [
      "image/png",
      "image/jpeg",
      "image/tiff",
      "application/pdf"
    ];

    function formatMiB(bytes) {
      return (bytes / 1048576).toFixed(2) + " MiB";
    }

    function getSelectedFiles() {
      var selected = [];

      if (filesInput) {
        selected = selected.concat(Array.from(filesInput.files));
      }

      if (folderInput) {
        selected = selected.concat(Array.from(folderInput.files));
      }

      return selected;
    }

    function showBatchMessage(message, isError) {
      if (!batchMessage) return;
      batchMessage.textContent = message;
      batchMessage.className = isError ? "alert alert-error" : "hint";
    }

    function refreshBatchPreview() {
      if (!summary || !fileList) return;

      var selected = getSelectedFiles();
      var totalBytes = selected.reduce(function (sum, file) {
        return sum + file.size;
      }, 0);

      fileList.replaceChildren();

      if (selected.length === 0) {
        summary.textContent = "No files selected yet.";
        showBatchMessage("", false);
        return;
      }

      var invalidCount = 0;
      var oversizedCount = 0;

      selected.forEach(function (file) {
        var item = document.createElement("li");
        var supported = acceptedExtensions.test(file.name) ||
                        acceptedTypes.indexOf(file.type) !== -1;
        var tooLarge = file.size > maxFileBytes;

        var details = file.name + " ? " + formatMiB(file.size);

        if (!supported) {
          details += " ? unsupported format";
          invalidCount++;
        } else if (tooLarge) {
          details += " ? exceeds 10 MiB file limit";
          oversizedCount++;
        } else {
          details += " ? ready";
        }

        item.textContent = details;
        fileList.appendChild(item);
      });

      summary.textContent =
        selected.length + " file(s) selected. Total size: " +
        formatMiB(totalBytes) + ".";

      var warnings = [];

      if (invalidCount > 0) {
        warnings.push(invalidCount + " unsupported file(s)");
      }

      if (oversizedCount > 0) {
        warnings.push(oversizedCount + " file(s) exceed the 10 MiB limit");
      }

      if (selected.length > maxFiles) {
        warnings.push("The batch exceeds the maximum of " + maxFiles + " files.");
      }

      if (totalBytes > maxTotalBytes) {
        warnings.push("The batch exceeds the total limit of " +
                      formatMiB(maxTotalBytes) + ".");
      }

      if (warnings.length > 0) {
        showBatchMessage(
          warnings.join(". ") +
          ". Unsupported or oversized individual files will be rejected " +
          "by the server; other valid files can still be processed.",
          true
        );
      } else {
        showBatchMessage(
          "The selection meets the configured batch limits. " +
          "The server will validate every file again.",
          false
        );
      }
    }

    if (filesInput) {
      filesInput.addEventListener("change", refreshBatchPreview);
    }

    if (folderInput) {
      folderInput.addEventListener("change", refreshBatchPreview);
    }

    batchForm.addEventListener("submit", function (event) {
      var selected = getSelectedFiles();
      var totalBytes = selected.reduce(function (sum, file) {
        return sum + file.size;
      }, 0);

      if (selected.length === 0) {
        event.preventDefault();
        showBatchMessage("Select multiple files or choose a folder first.", true);
        return;
      }

      if (selected.length > maxFiles) {
        event.preventDefault();
        showBatchMessage(
          "Batch rejected: " + selected.length +
          " files selected. The maximum is " + maxFiles +
          ". Reduce the selection before processing.",
          true
        );
        return;
      }

      if (totalBytes > maxTotalBytes) {
        event.preventDefault();
        showBatchMessage(
          "Batch rejected: total size is " + formatMiB(totalBytes) +
          ". The maximum is " + formatMiB(maxTotalBytes) +
          ". Reduce the selection before processing.",
          true
        );
        return;
      }

      if (batchButton) {
        batchButton.disabled = true;
        batchButton.textContent = "Processing batch, please wait...";
        batchForm.setAttribute("aria-busy", "true");
      }
    });

    window.addEventListener("pageshow", function (event) {
      if (event.persisted && batchButton) {
        batchButton.disabled = false;
        batchButton.textContent =
          batchButton.dataset.label || "Start batch processing";
        batchForm.removeAttribute("aria-busy");
      }
    });
  }

})();
// devHive: small site-wide behaviours (no libraries).
// The saved theme is already applied by the inline script in <head>;
// this file only handles the toggle button and copy buttons.

(function () {
  "use strict";

  // ---------------------------------------------------------------------------
  // Theme toggle (light / dark)
  // ---------------------------------------------------------------------------

  var root = document.documentElement;

  // Make the toggle button match the current theme
  function updateToggle(button, theme) {
    var isDark = theme === "dark";
    button.setAttribute("aria-pressed", isDark ? "true" : "false");
    button.setAttribute("aria-label", isDark ? "التبديل للوضع الفاتح" : "التبديل للوضع الداكن");

    var sun = button.querySelector(".icon-sun");
    var moon = button.querySelector(".icon-moon");
    // In dark mode show the sun (to go back to light), in light mode the moon
    if (sun) sun.hidden = !isDark;
    if (moon) moon.hidden = isDark;
  }

  document.querySelectorAll("[data-theme-toggle]").forEach(function (button) {
    updateToggle(button, root.getAttribute("data-theme"));

    button.addEventListener("click", function () {
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", next);
      try {
        localStorage.setItem("devhive-theme", next);
      } catch (e) {
        // Storage blocked (private mode): the theme still changes for this page
      }
      updateToggle(button, next);
    });
  });

  // ---------------------------------------------------------------------------
  // Copy to clipboard: <button data-copy="text to copy">نسخ</button>
  // ---------------------------------------------------------------------------

  document.querySelectorAll("[data-copy]").forEach(function (el) {
    el.addEventListener("click", function () {
      var text = el.getAttribute("data-copy");

      function showCopied() {
        var original = el.textContent;
        el.textContent = "تم النسخ ✓";
        setTimeout(function () {
          el.textContent = original;
        }, 1500);
      }

      if (navigator.clipboard && window.isSecureContext) {
        navigator.clipboard.writeText(text).then(showCopied, function () {
          window.prompt("انسخ النص:", text);
        });
      } else {
        // Older browsers or plain http: let the user copy it by hand
        window.prompt("انسخ النص:", text);
      }
    });
  });
})();

// =============================================================================
// Live parts: badges and the task board (chat has its own chat.js). Each one runs only on pages
// that have its elements, so this file is safe to load everywhere.
// =============================================================================

(function () {
  "use strict";

  function csrfToken() {
    var input = document.querySelector("input[name=csrfmiddlewaretoken]");
    if (input) return input.value;
    var match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  function postForm(url, data) {
    return fetch(url, {
      method: "POST",
      headers: { "X-CSRFToken": csrfToken(), "X-Requested-With": "fetch" },
      body: data,
      credentials: "same-origin",
    }).then(function (response) {
      return response.json().then(function (json) {
        if (!response.ok) throw new Error(json.error || "حصل خطأ");
        return json;
      });
    });
  }

  // ---------------------------------------------------------------------------
  // Bell and chat badges: refresh every 30 seconds
  // ---------------------------------------------------------------------------

  var script = document.querySelector("script[data-badges-url]");
  if (script) {
    var badgesUrl = script.getAttribute("data-badges-url");
    var setBadge = function (name, value) {
      document.querySelectorAll('[data-badge="' + name + '"]').forEach(function (el) {
        el.textContent = value > 99 ? "99+" : value;
        el.hidden = !value;
      });
    };
    var refresh = function () {
      if (document.hidden) return;
      fetch(badgesUrl, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (data) {
          if (!data) return;
          setBadge("notifications", data.notifications);
          setBadge("chat", data.chat);
        })
        .catch(function () {});
    };
    setInterval(refresh, 30000);
    document.addEventListener("visibilitychange", refresh);
  }

  // ---------------------------------------------------------------------------
  // Task board: drag a card to another column to change its status
  // ---------------------------------------------------------------------------

  var board = document.querySelector("[data-board]");
  if (board) {
    var dragged = null;

    var updateCounts = function () {
      board.querySelectorAll(".board-col").forEach(function (col) {
        var n = col.querySelectorAll("[data-task]").length;
        col.querySelector("[data-col-count]").textContent = n;
        var placeholder = col.querySelector(".board-empty");
        if (placeholder) placeholder.hidden = n > 0;
      });
    };

    board.querySelectorAll("[data-task]").forEach(function (card) {
      card.addEventListener("dragstart", function (event) {
        dragged = card;
        card.classList.add("dragging");
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", card.getAttribute("data-task"));
      });
      card.addEventListener("dragend", function () {
        card.classList.remove("dragging");
        board.querySelectorAll(".drop-target").forEach(function (el) { el.classList.remove("drop-target"); });
      });
    });

    board.querySelectorAll(".board-col").forEach(function (col) {
      var zone = col.querySelector("[data-dropzone]");
      col.addEventListener("dragover", function (event) {
        if (!dragged) return;
        event.preventDefault();
        col.classList.add("drop-target");
      });
      col.addEventListener("dragleave", function (event) {
        if (!col.contains(event.relatedTarget)) col.classList.remove("drop-target");
      });
      col.addEventListener("drop", function (event) {
        event.preventDefault();
        col.classList.remove("drop-target");
        if (!dragged) return;
        var card = dragged;
        var from = card.parentNode;
        if (from === zone) return;
        var status = col.getAttribute("data-status");
        zone.prepend(card);
        updateCounts();

        var data = new FormData();
        data.append("status", status);
        postForm(card.getAttribute("data-url"), data).catch(function (error) {
          // Put it back if the server refused
          from.prepend(card);
          updateCounts();
          alert(error.message);
        });
      });
    });
    updateCounts();
  }
})();

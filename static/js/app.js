// Diwan: small site-wide behaviours (no libraries).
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
        localStorage.setItem("diwan-theme", next);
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

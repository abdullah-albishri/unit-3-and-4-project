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
  // Side menu: start with the current page's link in view when the menu has to scroll
  // ---------------------------------------------------------------------------

  var menu = document.querySelector(".sidenav");
  var current = menu && menu.querySelector("a.active");
  if (current) {
    var hiddenBelow = current.getBoundingClientRect().bottom - menu.getBoundingClientRect().bottom;
    if (hiddenBelow > 0) menu.scrollTop += hiddenBelow + 12;
  }

  // ---------------------------------------------------------------------------
  // Bell and side menu badges: refresh every 10 seconds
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
          setBadge("incoming", data.incoming);
        })
        .catch(function () {});
    };
    setInterval(refresh, 10000);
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

// =============================================================================
// Profile page: tabs, and file inputs that upload as soon as a file is chosen.
// Without JavaScript every tab's content is simply shown one after another.
// =============================================================================

(function () {
  "use strict";

  document.querySelectorAll("[data-tabs]").forEach(function (list) {
    var tabs = Array.prototype.slice.call(list.querySelectorAll("a[href^='#']"));
    var panelOf = function (tab) { return document.getElementById("panel-" + tab.hash.slice(1)); };

    function select(tab) {
      tabs.forEach(function (other) {
        var active = other === tab;
        other.setAttribute("aria-selected", active ? "true" : "false");
        other.tabIndex = active ? 0 : -1;
        panelOf(other).hidden = !active;
      });
    }

    function fromHash() {
      return tabs.filter(function (tab) { return tab.hash === window.location.hash; })[0];
    }

    list.setAttribute("role", "tablist");
    tabs.forEach(function (tab, index) {
      var panel = panelOf(tab);
      tab.setAttribute("role", "tab");
      tab.setAttribute("aria-controls", panel.id);
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", tab.id);

      tab.addEventListener("click", function (event) {
        event.preventDefault();
        select(tab);
        // Keep the tab in the address, so refresh and shared links open it
        history.replaceState(null, "", tab.hash);
      });
      tab.addEventListener("keydown", function (event) {
        // The page is right-to-left: the left arrow goes to the next tab
        var step = { ArrowLeft: 1, ArrowRight: -1 }[event.key];
        if (!step) return;
        event.preventDefault();
        var next = tabs[(index + step + tabs.length) % tabs.length];
        next.focus();
        next.click();
      });
    });
    window.addEventListener("hashchange", function () {
      var tab = fromHash();
      if (tab) select(tab);
    });
    select(fromHash() || list.querySelector("[data-default]") || tabs[0]);
  });

  document.querySelectorAll("input[type=file][data-auto-submit]").forEach(function (input) {
    input.addEventListener("change", function () {
      if (input.files.length) input.form.submit();
    });
  });
})();

// =============================================================================
// Attachment fields: refuse too many or too big files before the form is sent,
// so nobody loses the text they wrote. (Chat has its own list in chat.js.)
// =============================================================================

(function () {
  "use strict";

  document.querySelectorAll("input[type=file][data-max-size]:not(#chat-files)").forEach(function (input) {
    input.addEventListener("change", function () {
      var maxFiles = Number(input.dataset.maxFiles);
      var maxSize = Number(input.dataset.maxSize);
      var files = Array.prototype.slice.call(input.files);
      var big = files.filter(function (file) { return file.size > maxSize; })[0];
      var error = "";
      if (files.length > maxFiles) error = "تقدر ترفق " + maxFiles + " ملفات بالكثير.";
      else if (big) error = "«" + big.name + "» أكبر من " + Math.floor(maxSize / 1048576) + " ميجا.";
      if (error) {
        input.value = "";
        alert(error);
      }
    });
  });
})();

// =============================================================================
// "New request" window. Links to the new request page open it instead of
// leaving the current page; its forms are sent with fetch and stay inside it.
// The server side is in workflow/modal.py. Without JavaScript the links open pages.
// =============================================================================

(function () {
  "use strict";

  var dialog = document.getElementById("request-modal");
  if (!dialog || typeof dialog.showModal !== "function") return;
  var body = dialog.querySelector("[data-modal-body]");
  var root = new URL(dialog.dataset.url, window.location.origin).pathname;
  var current = "";
  var opener = null;

  function inWindow(href) {
    var url = new URL(href, window.location.href);
    return url.origin === window.location.origin && url.pathname.indexOf(root) === 0 && url.pathname.indexOf(root + "smart") !== 0;
  }

  // The leave form: the end date may not be before the start date
  function setUpDates(scope) {
    var start = scope.querySelector("#id_start_date");
    var end = scope.querySelector("#id_end_date");
    if (!start || !end) return;
    var sync = function () {
      var minimum = start.value || start.min;
      end.min = minimum;
      end.setCustomValidity(end.value && end.value < minimum ? "تاريخ النهاية يجب ألا يسبق تاريخ البداية." : "");
    };
    ["input", "change"].forEach(function (type) { start.addEventListener(type, sync); });
    end.addEventListener("input", sync);
    sync();
  }
  setUpDates(document);

  function show(html) {
    body.innerHTML = html;
    body.scrollTop = 0;
    setUpDates(body);
    var title = body.querySelector("h1");
    if (title) {
      title.id = "request-modal-heading";
      dialog.setAttribute("aria-labelledby", title.id);
    }
    // Errors first, otherwise the first field
    var target = body.querySelector(".has-error :is(input, select, textarea), .msg.error, form :is(input, select, textarea)") || title;
    if (target) {
      if (!target.matches("input, select, textarea")) target.tabIndex = -1;
      target.focus();
    }
  }

  function load(url, options) {
    current = url;
    body.classList.add("is-loading");
    options = options || {};
    options.headers = { "X-Modal": "1", "X-Requested-With": "fetch" };
    options.credentials = "same-origin";
    return fetch(url, options)
      .then(function (response) {
        var type = response.headers.get("Content-Type") || "";
        if (type.indexOf("application/json") === 0) {
          return response.json().then(function (data) {
            if (data.redirect) window.location.assign(data.redirect);
          });
        }
        if (!response.ok && response.status !== 400) throw new Error();
        return response.text().then(show);
      })
      .catch(function () {
        show('<p class="msg error" role="alert">ما قدرنا نفتح الصفحة. تأكد من الاتصال وحاول مرة ثانية.</p>');
      })
      .then(function () { body.classList.remove("is-loading"); });
  }

  function open(url) {
    opener = document.activeElement;
    body.innerHTML = '<p class="modal-loading">جاري التحميل…</p>';
    if (!dialog.open) dialog.showModal();
    load(url);
  }

  document.addEventListener("click", function (event) {
    var link = event.target.closest("a[href]");
    if (!link || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    if (link.target || !inWindow(link.href)) return;
    event.preventDefault();
    if (dialog.open) load(link.href);
    else open(link.href);
  });

  body.addEventListener("submit", function (event) {
    var form = event.target;
    if ((form.method || "get").toLowerCase() !== "post") return;
    event.preventDefault();
    var action = new URL(form.getAttribute("action") || current, current || window.location.href).href;
    var buttons = form.querySelectorAll("[type=submit]");
    buttons.forEach(function (button) { button.disabled = true; });
    load(action, { method: "POST", body: new FormData(form, event.submitter) }).then(function () {
      buttons.forEach(function (button) { button.disabled = false; });
    });
  });

  dialog.querySelector("[data-modal-close]").addEventListener("click", function () { dialog.close(); });
  // A click on the dark area around the window closes it
  dialog.addEventListener("click", function (event) {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", function () {
    body.innerHTML = "";
    if (opener && opener.focus) opener.focus();
  });
})();

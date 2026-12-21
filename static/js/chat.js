(() => {
  const box = document.getElementById("chat-messages");
  const form = document.getElementById("chat-form");
  if (!box || !form) return;

  const input = document.getElementById("chat-input");
  const csrf = form.querySelector("[name=csrfmiddlewaretoken]").value;
  let lastId = Number(box.dataset.lastId || 0);
  const shown = new Set([...box.querySelectorAll("[data-message-id]")].map(node => node.dataset.messageId));

  // Files chosen but not sent yet
  const fileInput = document.getElementById("chat-files");
  const pendingBox = document.getElementById("chat-pending");
  const maxFiles = Number(fileInput.dataset.maxFiles);
  const maxSize = Number(fileInput.dataset.maxSize);
  let pending = [];

  function showPending() {
    pendingBox.querySelectorAll("img").forEach(img => URL.revokeObjectURL(img.src));
    pendingBox.replaceChildren(...pending.map(file => {
      const chip = document.createElement("span");
      chip.className = "pending-file";
      if (/^image\/(jpeg|png|webp|gif)$/.test(file.type)) {
        chip.append(Object.assign(document.createElement("img"), { src: URL.createObjectURL(file), alt: "" }));
      }
      const name = Object.assign(document.createElement("bdi"), { className: "one-line", textContent: file.name });
      const remove = Object.assign(document.createElement("button"), { type: "button", textContent: "×" });
      remove.setAttribute("aria-label", `إزالة ${file.name}`);
      remove.addEventListener("click", () => {
        pending = pending.filter(item => item !== file);
        showPending();
        input.focus();
      });
      chip.append(name, remove);
      return chip;
    }));
    pendingBox.hidden = !pending.length;
  }

  function addFiles(list) {
    const chosen = [...list];
    const tooBig = chosen.filter(file => file.size > maxSize);
    pending = pending.concat(chosen.filter(file => file.size <= maxSize));
    const errors = tooBig.map(file => `«${file.name}» أكبر من ${Math.floor(maxSize / 1048576)} ميجا.`);
    if (pending.length > maxFiles) {
      pending = pending.slice(0, maxFiles);
      errors.push(`تقدر ترفق ${maxFiles} ملفات بالكثير.`);
    }
    showPending();
    if (errors.length) alert(errors.join("\n"));
  }

  fileInput.addEventListener("change", () => {
    addFiles(fileInput.files);
    fileInput.value = ""; // so the same file can be chosen again
    input.focus();
  });
  input.addEventListener("paste", event => {
    if (!event.clipboardData?.files.length) return;
    event.preventDefault();
    addFiles(event.clipboardData.files);
  });

  // Same markup as templates/partials/attachments.html
  function attachments(files, onLoad) {
    const list = document.createElement("div");
    list.className = "attachments";
    files.forEach(file => {
      const link = document.createElement("a");
      link.href = file.url;
      if (file.image) {
        link.className = "attach-image";
        link.target = "_blank";
        link.rel = "noopener";
        const img = Object.assign(document.createElement("img"), { alt: file.name });
        img.addEventListener("load", onLoad);
        img.src = file.url;
        link.append(img);
      } else {
        link.className = "attach-file";
        const copy = document.createElement("span");
        copy.append(
          Object.assign(document.createElement("bdi"), { className: "one-line", textContent: file.name }),
          Object.assign(document.createElement("small"), { textContent: file.size })
        );
        link.append(Object.assign(document.createElement("span"), { textContent: "📄", ariaHidden: "true" }), copy);
      }
      list.append(link);
    });
    return list;
  }

  function addMessage(message) {
    const id = String(message.id);
    if (shown.has(id)) return;
    shown.add(id);
    const wasNearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 100;
    const article = document.createElement("article");
    article.className = `bubble-msg${message.mine ? " mine" : ""}`;
    article.dataset.messageId = id;
    if (!message.mine) {
      const sender = document.createElement("strong");
      sender.className = "meta";
      sender.textContent = message.sender;
      article.append(sender);
    }
    const scrollDown = () => { if (wasNearBottom) box.scrollTop = box.scrollHeight; };
    if (message.text) article.append(Object.assign(document.createElement("p"), { textContent: message.text }));
    if (message.files.length) article.append(attachments(message.files, scrollDown));
    const time = document.createElement("time");
    time.className = "meta";
    time.textContent = message.time;
    article.append(time);
    document.getElementById("chat-empty")?.remove();
    box.append(article);
    lastId = Math.max(lastId, Number(message.id));
    box.dataset.lastId = String(lastId);
    scrollDown();
  }

  async function poll() {
    // Fetching marks messages as read, so wait until the person is looking at the page
    if (document.hidden) return;
    try {
      const url = new URL(box.dataset.pollUrl, window.location.origin);
      url.searchParams.set("after", String(lastId));
      const response = await fetch(url, { headers: { "X-Requested-With": "fetch" } });
      if (!response.ok) return;
      const data = await response.json();
      data.messages.forEach(addMessage);
    } catch (_) { /* A later poll can recover from temporary network errors. */ }
  }
  window.setInterval(poll, 3000);
  document.addEventListener("visibilitychange", poll);

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const text = input.value;
    if ((!text.trim() && !pending.length) || input.disabled) return;
    const body = new FormData();
    body.append("text", text);
    pending.forEach(file => body.append("files", file, file.name));
    input.disabled = fileInput.disabled = true;
    form.classList.add("is-sending");
    try {
      const response = await fetch(form.action, {
        method: "POST", body, headers: { "X-Requested-With": "fetch", "X-CSRFToken": csrf }
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "تعذر إرسال الرسالة.");
      input.value = "";
      pending = [];
      showPending();
      addMessage(data.message);
    } catch (error) {
      input.value = text;
      alert(error.message || "تعذر إرسال الرسالة. حاول مرة ثانية.");
    } finally {
      input.disabled = fileInput.disabled = false;
      form.classList.remove("is-sending");
      input.focus();
    }
  });

  const summaryButton = document.getElementById("summary-button");
  const summaryBox = document.getElementById("summary-box");
  summaryButton?.addEventListener("click", async () => {
    summaryButton.disabled = true;
    const points = document.getElementById("summary-points");
    const note = document.getElementById("summary-note");
    summaryBox.hidden = false;
    points.replaceChildren(Object.assign(document.createElement("li"), { textContent: "جاري التلخيص…" }));
    note.textContent = "";
    try {
      const response = await fetch(summaryButton.dataset.url, { method: "POST", headers: { "X-CSRFToken": csrf, "X-Requested-With": "fetch" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "تعذر تلخيص المحادثة.");
      points.replaceChildren(...data.points.map(point => Object.assign(document.createElement("li"), { textContent: point })));
      if (!data.used_ai) note.textContent = "وضع تجريبي: ما فيه مفتاح ذكاء اصطناعي، هذا تلخيص بسيط.";
    } catch (error) { points.replaceChildren(Object.assign(document.createElement("li"), { textContent: error.message })); }
    finally { summaryButton.disabled = false; }
  });

  const suggestButton = document.getElementById("suggest-button");
  const suggestionBox = document.getElementById("suggestion-box");
  suggestButton?.addEventListener("click", async () => {
    suggestButton.disabled = true;
    suggestionBox.hidden = false;
    document.getElementById("suggestion-text").textContent = "جاري اقتراح رد…";
    document.getElementById("suggestion-note").textContent = "";
    try {
      const response = await fetch(suggestButton.dataset.url, { method: "POST", headers: { "X-CSRFToken": csrf, "X-Requested-With": "fetch" } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "تعذر اقتراح الرد.");
      document.getElementById("suggestion-text").textContent = data.reply;
      if (!data.used_ai) document.getElementById("suggestion-note").textContent = "وضع تجريبي: ما فيه مفتاح ذكاء اصطناعي، هذا رد تلقائي بسيط.";
    } catch (error) { document.getElementById("suggestion-text").textContent = error.message; }
    finally { suggestButton.disabled = false; }
  });
  document.getElementById("use-suggestion")?.addEventListener("click", () => {
    input.value = document.getElementById("suggestion-text").textContent;
    suggestionBox.hidden = true;
    input.focus();
  });
  document.getElementById("dismiss-suggestion")?.addEventListener("click", () => { suggestionBox.hidden = true; });
})();

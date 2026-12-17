(() => {
  const box = document.getElementById("chat-messages");
  const form = document.getElementById("chat-form");
  if (!box || !form) return;

  const input = document.getElementById("chat-input");
  const csrf = form.querySelector("[name=csrfmiddlewaretoken]").value;
  let lastId = Number(box.dataset.lastId || 0);
  const shown = new Set([...box.querySelectorAll("[data-message-id]")].map(node => node.dataset.messageId));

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
    const text = document.createElement("p");
    text.textContent = message.text;
    const time = document.createElement("time");
    time.className = "meta";
    time.textContent = message.time;
    article.append(text, time);
    document.getElementById("chat-empty")?.remove();
    box.append(article);
    lastId = Math.max(lastId, Number(message.id));
    box.dataset.lastId = String(lastId);
    if (wasNearBottom) box.scrollTop = box.scrollHeight;
  }

  async function poll() {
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

  form.addEventListener("submit", async event => {
    event.preventDefault();
    const text = input.value;
    if (!text.trim()) return;
    input.disabled = true;
    try {
      const response = await fetch(form.action, {
        method: "POST", body: new URLSearchParams({ text, csrfmiddlewaretoken: csrf }),
        headers: { "X-Requested-With": "fetch", "X-CSRFToken": csrf, "Content-Type": "application/x-www-form-urlencoded" }
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "تعذر إرسال الرسالة.");
      input.value = "";
      addMessage(data.message);
      input.focus();
    } catch (error) {
      input.value = text;
      alert(error.message || "تعذر إرسال الرسالة. حاول مرة ثانية.");
    } finally { input.disabled = false; }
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

const log = document.getElementById("log");
const form = document.getElementById("form");
const input = document.getElementById("question");
const button = form.querySelector("button");
let sessionId = Date.now().toString(36) + Math.random().toString(36).slice(2);

// Только textContent: текст карточек и вопросов не должен становиться HTML.
function add(parent, tag, text, className = "") {
  const el = document.createElement(tag);
  el.textContent = text;
  el.className = className;
  parent.append(el);
  return el;
}

function showAnswer(data) {
  const box = add(log, "div", "", "msg");
  data.text.split("\n").forEach((line, index) => {
    const isWarning = data.warnings.length > 0 && index < data.warnings.length;
    const isRefusal = data.source.startsWith("refusal");
    add(box, "p", line, isWarning || isRefusal ? "warning" : "");
  });
  if (data.explanation) add(box, "small", data.explanation);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = input.value.trim();
  if (!question) return;
  add(log, "div", question, "msg user");
  input.value = "";
  button.disabled = true;
  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, session_id: sessionId }),
    });
    const data = await response.json();
    if (!response.ok) {
      throw new Error(typeof data.detail === "string" ? data.detail : "Проверьте вопрос.");
    }
    showAnswer(data);
  } catch (error) {
    add(log, "div", "Не получилось ответить. " + error.message, "msg warning");
  } finally {
    button.disabled = false;
    log.scrollTop = log.scrollHeight;
    input.focus();
  }
});

document.getElementById("reset").addEventListener("click", async () => {
  try {
    await fetch("/api/session/reset", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    });
  } finally {
    log.replaceChildren();
    sessionId = Date.now().toString(36) + Math.random().toString(36).slice(2);
  }
});

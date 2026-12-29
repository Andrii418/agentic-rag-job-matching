const form = document.querySelector("#form");
const message = document.querySelector("#message");
const answers = document.querySelector("#answers");
const button = form.querySelector("button");

const VERDICTS = { found: "Jest w kodzie", partly: "Częściowo", possible: "Do sprawdzenia", missing: "Brak w kodzie", account: "Widać po samym koncie", unseen: "Tego kod nie pokaże" };
const NOTES = { none: "brak śladu w kodzie", possible: "podobny kod, do sprawdzenia", unseen: "tego kod nie pokaże" };
const PROBLEMS = {
  404: "Nie ma takiego konta na GitHubie.",
  422: "Wpisz login i przynajmniej jedno wymaganie.",
  429: "GitHub chwilowo ogranicza liczbę pytań. Spróbuj za kilka minut.",
};

function make(tag, text, name) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (name) element.className = name;
  return element;
}

function proof({ repo, path, line, start, code, url }) {
  const figure = make("figure");
  const caption = make("figcaption");
  const link = make("a", `${repo}/${path}, linia ${line}`);
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener";
  caption.append(link);
  const block = make("pre");
  code.forEach((text, number) => {
    const row = make("span", text || " ", start + number === line ? "proof" : "");
    row.dataset.line = start + number;
    block.append(row);
  });
  figure.append(caption, block);
  return figure;
}

function answer({ requirement, verdict, findings }) {
  const card = make("article");
  const head = make("div");
  head.append(make("h2", requirement), make("span", VERDICTS[verdict], `verdict ${verdict}`));
  card.append(head);
  for (const { skill, state, proofs } of findings) {
    if (skill) {
      const title = make("h3", skill);
      if (NOTES[state] && verdict !== "account" && verdict !== "unseen") title.append(make("span", `: ${NOTES[state]}`));
      card.append(title);
    } else if (NOTES[state] && proofs.length) {
      card.append(make("p", "W kodzie nie ma na to pewnego śladu. To fragmenty najbliższe znaczeniem.", "note"));
    }
    card.append(...proofs.map(proof));
  }
  return card;
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  button.disabled = true;
  answers.replaceChildren();
  message.textContent = "Czytam publiczny kod i szukam linijek…";
  try {
    const response = await fetch("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ login: form.login.value, requirements: form.requirements.value.split("\n").filter((line) => line.trim()) }),
    });
    if (!response.ok) throw new Error(PROBLEMS[response.status] ?? "Coś poszło nie tak. Spróbuj jeszcze raz.");
    const report = await response.json();
    message.textContent = `Przeczytane pliki: ${report.files}, repozytoria: ${report.repositories}.`;
    answers.replaceChildren(...report.answers.map(answer));
  } catch (error) {
    message.textContent = error instanceof TypeError ? "Brak połączenia z programem." : error.message;
  } finally {
    button.disabled = false;
  }
});

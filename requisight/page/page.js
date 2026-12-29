const VERDICTS = {
  found: "Jest",
  partly: "Częściowo",
  missing: "Brak",
  possible: "Do sprawdzenia",
  account: "Widać po koncie",
  unseen: "Kod tego nie pokaże",
};
const KINDS = { must: "Wymagane", nice: "Mile widziane", duty: "Zadania w tej pracy" };
const STEPS = { search: "Szuka w kodzie", find: "Sprawdza słowo", open: "Otwiera plik" };
const NOTES = {
  no_key: "Program działa bez modelu językowego, więc pokazuje sam wynik wyszukiwania.",
  ai_key: "Model językowy odrzucił klucz dostępu, więc widać sam wynik wyszukiwania.",
  ai_limit: "Dzisiejszy darmowy limit modelu językowego się skończył. Dalszy wynik pochodzi z samego wyszukiwania.",
  ai_error: "Model językowy teraz nie odpowiada. Dalszy wynik pochodzi z samego wyszukiwania.",
};
const REASONS = {
  possible: "W kodzie nie ma na to pewnego śladu. To fragmenty najbliższe znaczeniem.",
  account: "Pokazują to same repozytoria na koncie.",
  unseen: "O tym trzeba napisać w CV.",
  missing: "W kodzie nic na to nie wskazuje.",
};
const PROBLEMS = {
  unknown_account: "Nie ma takiego konta na GitHubie.",
  github_limit: "GitHub chwilowo ogranicza liczbę pytań. Spróbuj za kilka minut.",
  github_error: "GitHub teraz nie odpowiada. Spróbuj za chwilę.",
  no_requirements: "W tym tekście nie widać wymagań. Wklej całą treść oferty.",
  no_code: "Na tym koncie nie ma publicznego kodu.",
  failed: "Coś poszło nie tak. Spróbuj jeszcze raz.",
};

const at = (id) => document.getElementById(id);
const form = at("form");
const button = form.querySelector("button");
let rows, shown, running;

function make(tag, name = "", ...content) {
  const element = document.createElement(tag);
  if (name) element.className = name;
  element.append(...content);
  return element;
}

function link(url, text) {
  const element = make("a", "", text);
  Object.assign(element, { href: url, target: "_blank", rel: "noopener" });
  return element;
}

function proof({ repo, path, line, start, code, url }) {
  const block = make("pre");
  block.tabIndex = 0;
  code.forEach((text, number) => {
    const row = make("span", start + number === line ? "proof" : "", text || " ");
    row.dataset.line = start + number;
    block.append(row);
  });
  return make("figure", "", make("figcaption", "", link(url, `${repo}/${path}`), `, linia ${line}`), block);
}

function reasonOf({ verdict, reason, seen, absent }) {
  const parts = [reason];
  if (!reason && verdict !== "possible" && seen.length) parts.push(`W kodzie jest: ${seen.join(", ")}.`);
  if (absent.length) parts.push(`Nie ma śladu: ${absent.join(", ")}.`);
  return parts.filter(Boolean).join(" ") || (REASONS[verdict] ?? "");
}

function addRows(requirements) {
  for (const kind of Object.keys(KINDS)) {
    const own = requirements.filter((wanted) => wanted.kind === kind);
    if (!own.length) continue;
    const list = make("ul");
    for (const { id, text } of own) {
      const state = make("p", "state", "W kolejce");
      const body = make("div", "body");
      const item = make("li", "waiting", make("h4", "", text), state, body);
      rows.set(id, { item, state, body, verdict: null });
      list.append(item);
    }
    at("groups").append(make("section", "group", make("h3", "", KINDS[kind]), list));
  }
}

function showFilters() {
  const counts = {};
  for (const { verdict } of rows.values()) if (verdict) counts[verdict] = (counts[verdict] ?? 0) + 1;
  const buttons = Object.keys(VERDICTS)
    .filter((verdict) => counts[verdict])
    .map((verdict) => {
      const choice = make("button", verdict, `${VERDICTS[verdict]} `, make("b", "", String(counts[verdict])));
      choice.type = "button";
      choice.setAttribute("aria-pressed", String(shown === verdict));
      choice.addEventListener("click", () => {
        shown = shown === verdict ? null : verdict;
        showFilters();
      });
      return choice;
    });
  at("filters").replaceChildren(...buttons);
  for (const { item, verdict } of rows.values()) item.hidden = Boolean(shown) && verdict !== shown;
  for (const group of document.querySelectorAll(".group")) {
    group.hidden = [...group.querySelectorAll("li")].every((item) => item.hidden);
  }
}

function progress() {
  const done = [...rows.values()].filter(({ verdict }) => verdict).length;
  at("message").textContent = done < rows.size ? `Sprawdzone: ${done} z ${rows.size}` : "Piszę podsumowanie…";
}

function letterOf(text, proofs) {
  const paragraph = make("p");
  let plain = "";
  for (const part of text.split(/(\s*\[\d+\])/)) {
    const number = part.match(/^\s*\[(\d+)\]$/)?.[1];
    if (!number) {
      paragraph.append(part);
      plain += part;
      continue;
    }
    const { name, url } = proofs[number - 1];
    const mark = link(url, number);
    mark.title = name;
    paragraph.append(make("sup", "", mark));
    plain += ` (${url})`;
  }
  return [paragraph, plain];
}

function copyButton(text) {
  const copy = make("button", "copy", "Skopiuj z linkami");
  copy.type = "button";
  copy.addEventListener("click", async () => {
    await navigator.clipboard.writeText(text);
    copy.textContent = "Skopiowane";
    setTimeout(() => (copy.textContent = "Skopiuj z linkami"), 2000);
  });
  return copy;
}

const on = {
  note: ({ code }) => {
    at("note").textContent = NOTES[code];
    at("note").hidden = false;
  },
  offer: ({ title, requirements }) => {
    at("title").textContent = title || "Wymagania z oferty";
    addRows(requirements);
    at("report").hidden = false;
    at("message").textContent = "Czytam publiczny kod…";
    if (innerWidth <= 900) at("report").scrollIntoView({ behavior: "smooth" });
  },
  account: ({ login, files, repositories }) => {
    at("account").textContent = `Konto ${login}. Przeczytane pliki: ${files}, repozytoria: ${repositories}.`;
  },
  step: ({ id, action, text }) => {
    const { state, item } = rows.get(id);
    item.className = "working";
    state.replaceChildren(`${STEPS[action]}: `, make("span", "", text));
  },
  verdict: (event) => {
    const row = rows.get(event.id);
    row.verdict = event.verdict;
    row.item.className = event.verdict;
    row.state.textContent = VERDICTS[event.verdict];
    const reason = reasonOf(event);
    const [first, ...others] = event.proofs.map(proof);
    row.body.replaceChildren();
    if (reason) row.body.append(make("p", "", reason));
    if (first) row.body.append(first);
    if (others.length) {
      row.body.append(make("details", "", make("summary", "", `Więcej miejsc: ${others.length}`), ...others));
    }
    showFilters();
    progress();
  },
  advice: ({ add, letter, questions, proofs }) => {
    const parts = [];
    if (add.length) {
      const items = add.map(({ repository, what, point }) => {
        const about = rows.get(point)?.item.querySelector("h4").textContent;
        return make("li", "", make("strong", "", repository), make("p", "", what), make("small", "", `Pokaże: ${about}`));
      });
      parts.push(make("section", "", make("h3", "", "Co warto dobudować"), make("ol", "", ...items)));
    }
    if (letter) {
      const [paragraph, plain] = letterOf(letter, proofs);
      parts.push(make("section", "letter", make("h3", "", "Tekst do aplikacji"), paragraph, copyButton(plain)));
    }
    if (questions.length) {
      const items = questions.map(({ question, proof: number }) => {
        const { name, url } = proofs[number - 1];
        return make("li", "", make("p", "", question), make("small", "", link(url, name)));
      });
      parts.push(make("section", "", make("h3", "", "O co mogą zapytać na rozmowie"), make("ol", "", ...items)));
    }
    at("advice").replaceChildren(...parts);
  },
  problem: ({ code }) => {
    at("report").hidden = true;
    throw new Error(PROBLEMS[code] ?? PROBLEMS.failed);
  },
  done: () => {
    at("message").textContent = "Gotowe.";
  },
};

async function* events(response) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let rest = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const lines = (rest + value).split("\n");
    rest = lines.pop();
    for (const line of lines) if (line) yield JSON.parse(line);
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  running?.abort();
  running = new AbortController();
  rows = new Map();
  shown = null;
  button.disabled = true;
  at("report").hidden = true;
  at("note").hidden = true;
  for (const id of ["groups", "filters", "advice", "account"]) at(id).replaceChildren();
  at("message").textContent = "Czytam ofertę…";
  let finished = false;
  try {
    const response = await fetch("/api/analyses", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ login: form.login.value, offer: form.offer.value }),
      signal: running.signal,
    });
    if (!response.ok) throw new Error(PROBLEMS.failed);
    for await (const told of events(response)) {
      on[told.type]?.(told);
      finished ||= told.type === "done";
    }
    if (!finished) throw new Error("Połączenie zostało przerwane. Spróbuj jeszcze raz.");
  } catch (error) {
    at("message").textContent = error instanceof TypeError ? "Brak połączenia z programem." : error.message;
    at("message").scrollIntoView({ block: "nearest" });
  } finally {
    button.disabled = false;
  }
});

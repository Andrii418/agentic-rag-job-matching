const texts = await (await fetch("texts.json")).json();
const wanted = [new URLSearchParams(location.search).get("lang"), localStorage.getItem("language")];
const known = wanted.find((language) => language in texts);
let chosen = known ?? (navigator.languages.some((language) => language.startsWith("pl")) ? "pl" : "en");

export const language = () => chosen;

export function choose(next) {
  chosen = next;
  localStorage.setItem("language", next);
}

export function t(key, values = {}) {
  return texts[chosen][key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

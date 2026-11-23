import type { ConnectionStart } from "../shared/github.ts";

// The page a GitHub connection starts from (ADR 0035): a form that posts the manifest of the App to GitHub. The only
// document of the Observatory that may submit one there: rendered here, out of the interface, with a content security
// policy of its own and no script, in the language and the theme the interface gives in the address.

interface PageTexts {
  title: string;
  text: string;
  create: string;
  back: string;
}

export const CONNECT_TEXTS: Record<"en" | "fr" | "es" | "de", PageTexts> = {
  en: {
    title: "Create the GitHub App of {account}",
    text: "GitHub opens its own page, where you confirm, then brings you back here. Its answer is good for an hour.",
    create: "Continue on GitHub",
    back: "Back to Account",
  },
  fr: {
    title: "Créer la GitHub App de {account}",
    text: "GitHub ouvre sa propre page, où vous confirmez, puis vous ramène ici. Sa réponse vaut une heure.",
    create: "Continuer sur GitHub",
    back: "Retour au compte",
  },
  es: {
    title: "Crear la GitHub App de {account}",
    text: "GitHub abre su propia página, donde confirmas, y te trae de vuelta aquí. Su respuesta vale una hora.",
    create: "Continuar en GitHub",
    back: "Volver a la cuenta",
  },
  de: {
    title: "GitHub App von {account} erstellen",
    text: "GitHub öffnet eine eigene Seite, auf der du bestätigst, und bringt dich dann hierher zurück. Die Antwort gilt eine Stunde.",
    create: "Weiter zu GitHub",
    back: "Zurück zum Konto",
  },
};

/** The content security policy of that page: no script, and its form to GitHub alone (githubUrl; "" for this server). */
export function connectPolicy(githubUrl: string) {
  return {
    defaultSrc: ["'none'"],
    styleSrc: ["'unsafe-inline'"],
    frameAncestors: ["'none'"],
    baseUri: ["'none'"],
    formAction: [githubUrl || "'self'"],
  };
}

function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (character) => `&#${character.charCodeAt(0)};`);
}

const DARK = "--bg:#0e0c22;--raise:#17143a;--ink:#f3f1ff;--mute:#a8a3c7;--line:#2b2850;--strong:#f3f1ff;--on-strong:#14112e;--link:#c9c1ff;color-scheme:dark";
const LIGHT = "--bg:#f6f4fb;--raise:#fff;--ink:#14112e;--mute:#4e4970;--line:#d9d4ec;--strong:#14112e;--on-strong:#fff;--link:#4a3db8;color-scheme:light";

export function connectPage(start: Pick<ConnectionStart, "account" | "action" | "manifest">, state: string, language: string | undefined, theme: string | undefined): string {
  const lang = language !== undefined && Object.hasOwn(CONNECT_TEXTS, language) ? (language as keyof typeof CONNECT_TEXTS) : "en";
  const texts = CONNECT_TEXTS[lang];
  const title = escapeHtml(texts.title.replace("{account}", start.account));
  const colors = theme === "dark" ? `:root{${DARK}}` : theme === "light" ? `:root{${LIGHT}}` : `:root{${LIGHT}}@media (prefers-color-scheme:dark){:root{${DARK}}}`;
  return `<!doctype html>
<html lang="${lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${title} · Observatory</title>
<style>
${colors}
*{box-sizing:border-box}
body{margin:0;min-height:100dvh;display:grid;place-items:center;padding:16px;background:var(--bg);color:var(--ink);font:16px/1.5 Geist,system-ui,sans-serif}
main{width:100%;max-width:440px;display:grid;gap:16px;padding:24px;border:1px solid var(--line);border-radius:24px;background:var(--raise)}
h1{margin:0;font-size:24px;line-height:1.2;letter-spacing:-.02em;overflow-wrap:anywhere}
p{margin:0;color:var(--mute)}
button{width:100%;min-height:52px;border:0;border-radius:14px;background:var(--strong);color:var(--on-strong);font:inherit;font-weight:600;cursor:pointer}
a{display:block;padding:12px 0;text-align:center;color:var(--link)}
:focus-visible{outline:2px solid var(--link);outline-offset:2px}
</style>
</head>
<body>
<main>
<h1>${title}</h1>
<p>${escapeHtml(texts.text)}</p>
<form method="post" action="${escapeHtml(`${start.action}?state=${state}`)}">
<input type="hidden" name="manifest" value="${escapeHtml(JSON.stringify(start.manifest))}">
<button type="submit">${escapeHtml(texts.create)}</button>
</form>
<a href="/account">${escapeHtml(texts.back)}</a>
</main>
</body>
</html>
`;
}

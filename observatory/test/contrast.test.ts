// The contrasts of the Equinox tokens (spec #195: at least 4.5:1, labels included), read in the very
// stylesheet the build serves: the light tokens of the first :root block, the dark ones of .dark. A
// translucent colour is laid on the page background first, as the browser would.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

const css = readFileSync(new URL("../src/style.css", import.meta.url), "utf8");

type Rgba = [number, number, number, number];

/** The custom properties of the first block opened by this selector, as written. */
function block(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`);
  const body = css.slice(start, css.indexOf("\n}", start));
  const tokens: Record<string, string> = {};
  for (const [, name, value] of body.matchAll(/--([a-z0-9-]+):\s*([^;]+);/g)) {
    if (name && value) tokens[name] = value.trim();
  }
  return tokens;
}

/** A colour written #rrggbb or rgb(r g b / a). */
function parse(value: string): Rgba {
  const digits = /^#([0-9a-f]{6})$/i.exec(value)?.[1];
  if (digits) return [0, 2, 4].map((at) => parseInt(digits.slice(at, at + 2), 16)).concat(1) as Rgba;
  const rgb = /^rgb\((\d+) (\d+) (\d+)(?: \/ ([\d.]+))?\)$/.exec(value);
  if (rgb) return [Number(rgb[1]), Number(rgb[2]), Number(rgb[3]), Number(rgb[4] ?? 1)];
  throw new Error(`not a colour: ${value}`);
}

/** The colour seen once laid on an opaque background. */
function over([r, g, b, a]: Rgba, [br, bg, bb]: Rgba): Rgba {
  return [r * a + br * (1 - a), g * a + bg * (1 - a), b * a + bb * (1 - a), 1];
}

/** The relative luminance of WCAG 2.1. */
function luminance([r, g, b]: Rgba): number {
  const linear = (channel: number) => {
    const c = channel / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
}

function contrast(text: Rgba, background: Rgba): number {
  const [a, b] = [luminance(text), luminance(background)];
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

const light = block(":root");
const themes = { light, dark: { ...light, ...block(".dark") } };

/** The pairs of text and background the pages draw, each to reach 4.5:1. */
const TEXTS = ["ink", "mute", "faint", "link", "ok", "warn", "bad", "highlight"];
const SURFACES = ["bg", "side", "raise", "raise-2"];
const PAIRS: [string, string][] = [
  ...TEXTS.flatMap((text) => SURFACES.map((surface): [string, string] => [text, surface])),
  ["ink", "nav-on"],
  ["mute", "nav-on"],
  ["ink", "select"],
  ["on-strong", "strong"],
  ["on-warn", "warn"],
  ["on-bad", "bad"],
  ["warn", "warn-soft"],
  ["bad", "bad-soft"],
  ["highlight", "highlight-soft"],
];

describe.each(Object.entries(themes))("the %s tokens", (_, tokens: Record<string, string>) => {
  /** A token of the theme, which must exist. */
  const token = (name: string): string => {
    const value = tokens[name];
    if (value === undefined) throw new Error(`--${name} is missing`);
    return value;
  };
  const page = parse(token("bg"));
  const colour = (name: string) => over(parse(token(name)), page);

  it.each(PAIRS)("give --%s on --%s a contrast of at least 4.5:1", (text, background) => {
    expect(contrast(colour(text), colour(background))).toBeGreaterThanOrEqual(4.5);
  });
});

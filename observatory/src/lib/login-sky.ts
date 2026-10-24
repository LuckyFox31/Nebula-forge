// The sky of the login page, as numbers: where each star sits, how big and bright it is, how fast it
// twinkles, and which way it streaks when the dome opens (the warp, away from the middle of the
// screen). Drawn from a fixed seed, so that the sky is the same at every visit and in every test,
// like the mockup's. No Vue here: the page only turns these numbers into styles.

/** How many stars the login page draws. */
export const LOGIN_STAR_COUNT = 170;

/** How long the warp lasts after a successful sign-in, in milliseconds, before the overview opens. */
export const WARP_MS = 1050;

/** How long the card shakes after a wrong password, in milliseconds. */
export const SHAKE_MS = 450;

/** The point the stars streak away from, in percent of the screen: a little above its middle. */
const WARP_CENTRE = { x: 50, y: 45 } as const;

export interface LoginStar {
  /** Its position, in percent of the screen. */
  x: number;
  y: number;
  /** Its diameter, in pixels. */
  size: number;
  /** Its brightness, from 0.4 to 1. */
  brightness: number;
  /** The direction it streaks to during the warp, in degrees: away from the warp centre. */
  angle: number;
  /** The length of one twinkle, in seconds, and where in it the star starts (a negative delay). */
  duration: number;
  delay: number;
}

/**
 * A generator of numbers in [0, 1), the Park-Miller one of the mockup: the same seed gives the same
 * sky.
 */
function seeded(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 16807) % 2147483647;
    return (state - 1) / 2147483646;
  };
}

/** The stars of the login page: most small, a few bigger, each with its own twinkle. */
export function loginStars(count = LOGIN_STAR_COUNT, seed = 7): LoginStar[] {
  const random = seeded(seed);
  return Array.from({ length: count }, () => {
    const x = random() * 100;
    const y = random() * 100;
    const size = random() < 0.85 ? 1 + random() * 1.3 : 2 + random() * 1.8;
    return {
      x,
      y,
      size,
      angle: (Math.atan2(y - WARP_CENTRE.y, x - WARP_CENTRE.x) * 180) / Math.PI,
      brightness: 0.4 + random() * 0.6,
      duration: 3 + random() * 6,
      delay: -random() * 8,
    };
  });
}

/** How far each layer of the sky moves with the pointer, in pixels at the edge of the screen. */
const PARALLAX = {
  clouds: { x: -28, y: -22 },
  stars: { x: -12, y: -10 },
} as const;

export type ParallaxLayer = keyof typeof PARALLAX;

/**
 * The offset of a layer for a pointer at (x, y) of a screen of the given size: the clouds, nearer,
 * move more than the stars, both against the pointer, none when it rests in the middle.
 */
export function parallaxOffset(
  layer: ParallaxLayer,
  pointer: { x: number; y: number },
  screen: { width: number; height: number },
): { x: number; y: number } {
  if (screen.width <= 0 || screen.height <= 0) return { x: 0, y: 0 };
  const across = Math.min(1, Math.max(-1, (pointer.x / screen.width - 0.5) * 2));
  const down = Math.min(1, Math.max(-1, (pointer.y / screen.height - 0.5) * 2));
  // Adding 0 turns a -0 (the middle, times a negative factor) into 0.
  return { x: across * PARALLAX[layer].x + 0, y: down * PARALLAX[layer].y + 0 };
}

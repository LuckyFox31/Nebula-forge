// The sky of the login page: the same at every visit, its stars on the screen, each streaking away
// from the middle during the warp, and the parallax that moves the clouds more than the stars.
import { describe, expect, it } from "vitest";
import { LOGIN_STAR_COUNT, loginStars, parallaxOffset } from "../src/lib/login-sky.ts";

describe("loginStars", () => {
  it("draws the same sky from the same seed", () => {
    expect(loginStars()).toEqual(loginStars());
    expect(loginStars(10, 1)).not.toEqual(loginStars(10, 2));
  });

  it("puts every star on the screen, with a size, a brightness and a twinkle of its own", () => {
    const stars = loginStars();
    expect(stars).toHaveLength(LOGIN_STAR_COUNT);
    for (const star of stars) {
      expect(star.x).toBeGreaterThanOrEqual(0);
      expect(star.x).toBeLessThan(100);
      expect(star.y).toBeGreaterThanOrEqual(0);
      expect(star.y).toBeLessThan(100);
      expect(star.size).toBeGreaterThanOrEqual(1);
      expect(star.size).toBeLessThanOrEqual(3.8);
      expect(star.brightness).toBeGreaterThanOrEqual(0.4);
      expect(star.brightness).toBeLessThanOrEqual(1);
      expect(star.duration).toBeGreaterThanOrEqual(3);
      expect(star.delay).toBeLessThanOrEqual(0);
    }
  });

  it("streaks each star away from the middle of the screen", () => {
    for (const star of loginStars()) {
      const radians = (star.angle * Math.PI) / 180;
      // The direction of the streak points from the warp centre towards the star.
      expect(Math.cos(radians) * (star.x - 50) + Math.sin(radians) * (star.y - 45)).toBeGreaterThanOrEqual(0);
    }
  });
});

describe("parallaxOffset", () => {
  const screen = { width: 1000, height: 800 };

  it("does not move the sky while the pointer rests in the middle", () => {
    expect(parallaxOffset("clouds", { x: 500, y: 400 }, screen)).toEqual({ x: 0, y: 0 });
  });

  it("moves the clouds more than the stars, against the pointer", () => {
    const clouds = parallaxOffset("clouds", { x: 1000, y: 800 }, screen);
    const stars = parallaxOffset("stars", { x: 1000, y: 800 }, screen);
    expect(clouds).toEqual({ x: -28, y: -22 });
    expect(stars).toEqual({ x: -12, y: -10 });
  });

  it("keeps the offset within the edge when the pointer leaves the screen", () => {
    expect(parallaxOffset("stars", { x: -400, y: 5000 }, screen)).toEqual({ x: 12, y: -10 });
    expect(parallaxOffset("stars", { x: 10, y: 10 }, { width: 0, height: 0 })).toEqual({ x: 0, y: 0 });
  });
});

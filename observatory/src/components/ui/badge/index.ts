import { cva, type VariantProps } from "class-variance-authority";

export { default as Badge } from "./Badge.vue";

// The chips of Equinox (spec #195): 24 px high, 6 px of radius, Geist Mono 11 px in capitals, an
// outline of the colour of their text. Add normal-case for a value whose case matters (a git
// reference, a version, a host).
//   outline      neutral: muted text, outlined by the line (GLOBAL, PERMANENT, HTTP…)
//   ok           ok (LIVE, APPROVED, SAVED)
//   warn         warn (PAUSED, NOT APPROVED, TOKEN MISSING)
//   destructive  bad (FAILED, INVALID)
//   highlight    the accent (UPDATE AVAILABLE, a kind of Pulsar, a pending request)
//   secondary    soft: the second raised surface, no outline
//   default      filled with the strong surface
export const badgeVariants = cva(
  "inline-flex h-6 w-fit shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-sm border px-2 font-mono text-[11px] leading-none font-medium tracking-[0.04em] uppercase [&>svg]:pointer-events-none [&>svg]:size-3",
  {
    variants: {
      variant: {
        default: "border-transparent bg-strong text-on-strong",
        secondary: "border-transparent bg-raise-2 text-ink",
        outline: "border-line text-mute",
        ok: "border-ok text-ok",
        warn: "border-warn text-warn",
        destructive: "border-bad text-bad",
        highlight: "border-highlight text-highlight",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export type BadgeVariants = VariantProps<typeof badgeVariants>;

import type { VariantProps } from "class-variance-authority"
import { cva } from "class-variance-authority"

export { default as Button } from "./Button.vue"

// The buttons of Equinox (spec #195): 40 px high, 12 px of radius, Geist 13 px medium.
//   default      filled: the strong surface (ink in light, near white in dark), for the main action
//   outline      the "ghost" of the mockup: transparent, outlined by the line, for the other actions
//   secondary    soft: the second raised surface, no outline
//   ghost        nothing until hovered: the icon buttons, quiet links
//   destructive  outlined in bad, for what deletes or revokes
//   link         a link that looks like one
// The focus is a ring of the highlight, 2 px, a little apart; disabled is 40 % opaque.
export const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-lg text-[13px] leading-none font-medium transition-colors disabled:pointer-events-none disabled:opacity-40 [&_svg]:pointer-events-none [&_svg:not([class*='size-'])]:size-4 shrink-0 [&_svg]:shrink-0 outline-none focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-highlight aria-invalid:shadow-[inset_0_0_0_2px_var(--bad)]",
  {
    variants: {
      variant: {
        default:
          "bg-strong text-on-strong hover:bg-strong/90",
        destructive:
          "bg-transparent text-bad shadow-[inset_0_0_0_1px_var(--bad)] hover:bg-bad-soft",
        outline:
          "bg-transparent text-ink shadow-[inset_0_0_0_1px_var(--line)] hover:bg-raise-2",
        secondary:
          "bg-raise-2 text-ink hover:bg-nav-on",
        ghost:
          "text-mute hover:bg-raise-2 hover:text-ink",
        link: "h-auto! px-0! text-link underline-offset-4 hover:underline",
      },
      size: {
        "default": "h-10 px-4 has-[>svg]:px-3.5",
        "xs": "h-7 gap-1 rounded-md px-2 text-xs has-[>svg]:px-1.5 [&_svg:not([class*='size-'])]:size-3",
        "sm": "h-9 gap-1.5 px-3 has-[>svg]:px-2.5",
        "lg": "h-11 px-5 text-sm has-[>svg]:px-4",
        "icon": "size-9 rounded-md",
        "icon-xs": "size-6 rounded-sm [&_svg:not([class*='size-'])]:size-3",
        "icon-sm": "size-8 rounded-md",
        "icon-lg": "size-11",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
)
export type ButtonVariants = VariantProps<typeof buttonVariants>

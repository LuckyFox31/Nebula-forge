import type { VariantProps } from "class-variance-authority"
import { cva } from "class-variance-authority"

export { default as Toggle } from "./Toggle.vue"

// The segments of Equinox (a range of the history, a length of access, a filter): pills 36 px high,
// outlined by the line and muted when off, filled with the strong surface when on; outline adds a
// soft hover. A ToggleGroup sets them 4 px apart (spacing 1), as the segments of the mockup.
export const toggleVariants = cva(
  "inline-flex items-center justify-center gap-2 text-[13px] leading-none font-medium text-mute hover:text-ink disabled:pointer-events-none disabled:opacity-40 data-[state=on]:bg-strong data-[state=on]:text-on-strong data-[state=on]:shadow-none [&_svg]:pointer-events-none [&_svg:not([class*='size-'])]:size-4 [&_svg]:shrink-0 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-highlight outline-none transition-[color,background-color,box-shadow] aria-invalid:shadow-[inset_0_0_0_1px_var(--bad)] whitespace-nowrap",
  {
    variants: {
      variant: {
        default: "rounded-full bg-transparent shadow-[inset_0_0_0_1px_var(--line)]",
        outline:
          "rounded-full bg-transparent shadow-[inset_0_0_0_1px_var(--line)] hover:not-data-[state=on]:bg-raise-2",
      },
      size: {
        default: "h-9 px-3.5 min-w-9",
        sm: "h-8 px-3 min-w-8",
        lg: "h-10 px-4 min-w-10",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
)

export type ToggleVariants = VariantProps<typeof toggleVariants>

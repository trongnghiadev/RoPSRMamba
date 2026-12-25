import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-md text-sm font-medium whitespace-nowrap transition-colors duration-150 disabled:cursor-default disabled:opacity-60 pointer-coarse:min-h-11 pointer-coarse:min-w-11 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground enabled:hover:bg-primary-hover enabled:active:bg-primary-active",
        secondary: "bg-secondary text-secondary-foreground enabled:hover:bg-accent enabled:hover:text-accent-foreground",
        outline: "border border-input bg-card enabled:hover:bg-accent enabled:hover:text-accent-foreground",
        // một lựa chọn trong nhóm: dùng cho thẻ (data-state) và nút bật tắt (aria-pressed)
        segment:
          "data-[state=active]:bg-primary data-[state=active]:text-primary-foreground data-[state=inactive]:hover:bg-card aria-pressed:bg-primary aria-pressed:text-primary-foreground aria-[pressed=false]:enabled:hover:bg-card",
        ghost: "hover:bg-accent hover:text-accent-foreground",
      },
      size: {
        default: "h-9 px-4",
        sm: "h-8 px-3",
        icon: "size-9",
        segment: "h-8 px-3",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  }
)

function Button({
  className,
  variant,
  size,
  asChild = false,
  ...props
}: React.ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean }) {
  const Comp = asChild ? Slot.Root : "button"
  return <Comp data-slot="button" type={asChild ? undefined : "button"} className={cn(buttonVariants({ variant, size, className }))} {...props} />
}

export { Button }

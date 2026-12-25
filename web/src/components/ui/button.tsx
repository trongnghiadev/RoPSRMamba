import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"
import { Slot } from "radix-ui"

const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-md text-sm font-medium whitespace-nowrap transition-colors duration-150 disabled:cursor-default disabled:opacity-60 pointer-coarse:min-h-11 pointer-coarse:min-w-11 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "bg-primary text-primary-foreground shadow-card enabled:hover:bg-primary-hover enabled:active:bg-primary-active [a&]:hover:bg-primary-hover",
        outline: "border bg-card text-card-foreground shadow-card enabled:hover:bg-accent enabled:hover:text-accent-foreground",
        // một lựa chọn trong nhóm: dùng cho thẻ (data-state) và nút bật tắt (aria-pressed)
        segment:
          "border border-transparent text-muted-foreground enabled:hover:text-foreground data-[state=active]:border-border data-[state=active]:bg-card data-[state=active]:text-foreground data-[state=active]:shadow-card aria-pressed:border-border aria-pressed:bg-card aria-pressed:text-foreground aria-pressed:shadow-card dark:data-[state=active]:bg-accent dark:aria-pressed:bg-accent",
        ghost: "hover:bg-accent hover:text-accent-foreground",
      },
      size: {
        default: "h-9 px-4 has-[>svg]:px-3",
        sm: "h-8 px-3 has-[>svg]:px-2.5",
        icon: "size-9",
        segment: "h-7 px-2.5",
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

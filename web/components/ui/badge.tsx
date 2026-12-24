import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

const badgeVariants = cva("inline-flex w-fit max-w-full items-center gap-1 rounded-2xl border px-2.5 py-0.5 text-[0.8125rem] leading-[1.4] font-medium", {
  variants: {
    variant: {
      rop: "border-rop bg-rop text-rop-foreground",
      clear: "border-muted-foreground bg-card text-card-foreground",
      unknown: "border-dashed border-muted-foreground bg-card text-muted-foreground",
      origin: "rounded-md text-sm border-muted-foreground bg-card text-muted-foreground",
    },
  },
  defaultVariants: { variant: "origin" },
})

function Badge({ className, variant, ...props }: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span data-slot="badge" data-variant={variant ?? "origin"} className={cn(badgeVariants({ variant }), className)} {...props} />
}

export { Badge }

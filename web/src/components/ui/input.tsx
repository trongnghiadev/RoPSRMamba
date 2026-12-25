import * as React from "react"
import { cn } from "cn"

function Input({ className, ...props }: React.ComponentProps<"input">) {
  return <input data-slot="input" className={cn("h-10 w-full min-w-0 rounded-full border border-input bg-card px-4 text-sm text-card-foreground placeholder:text-muted-foreground pointer-coarse:h-11", className)} {...props} />
}

export { Input }

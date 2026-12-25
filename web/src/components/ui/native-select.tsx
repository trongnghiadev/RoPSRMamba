import * as React from "react"
import { cn } from "cn"
import { ChevronDownIcon } from "lucide-react"

function NativeSelect({ className, ...props }: React.ComponentProps<"select">) {
  return (
    <div className="relative w-fit max-w-full" data-slot="native-select-wrapper">
      <select
        data-slot="native-select"
        className={cn("h-9 w-full min-w-0 appearance-none truncate rounded-md border border-input bg-card pr-8 pl-3 text-sm text-card-foreground aria-invalid:border-error pointer-coarse:h-11", className)}
        {...props}
      />
      <ChevronDownIcon className="pointer-events-none absolute top-1/2 right-2.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
    </div>
  )
}

export { NativeSelect }

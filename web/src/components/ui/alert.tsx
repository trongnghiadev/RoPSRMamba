import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

const alertVariants = cva(
  "grid w-full grid-cols-[auto_1fr] items-start gap-x-3 rounded-lg border px-4 py-3 text-sm [&>svg]:mt-0.5 [&>svg]:size-4",
  {
    variants: {
      variant: {
        neutral: "bg-card text-muted-foreground",
        success: "border-success/30 bg-success-soft [&>svg]:text-success",
        warning: "border-warning/35 bg-warning-soft [&>svg]:text-warning",
        error: "border-error/30 bg-error-soft [&>svg]:text-error",
      },
    },
    defaultVariants: { variant: "neutral" },
  }
)

/** Chỉ lỗi mới được đọc lên ngay (`role="alert"`). */
function Alert({ className, variant, ...props }: React.ComponentProps<"div"> & VariantProps<typeof alertVariants>) {
  return <div data-slot="alert" role={variant === "error" ? "alert" : undefined} className={cn(alertVariants({ variant }), className)} {...props} />
}

export { Alert }

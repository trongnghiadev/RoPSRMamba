import * as React from "react"
import { cva, type VariantProps } from "class-variance-authority"
import { cn } from "cn"

const alertVariants = cva(
  "grid w-full grid-cols-[auto_1fr] items-start gap-x-3 rounded-md px-4 py-3 text-base [&>svg]:mt-1 [&>svg]:size-4",
  {
    variants: {
      variant: {
        neutral: "bg-neutral-soft [&>svg]:text-neutral",
        success: "bg-success-soft [&>svg]:text-success",
        warning: "bg-warning-soft [&>svg]:text-warning",
        error: "bg-error-soft [&>svg]:text-error",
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

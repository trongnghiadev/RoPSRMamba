import * as React from "react"
import { cn } from "cn"

/** `label` đặt tên cho khung cuộn để tới được bằng bàn phím. Bảng dài thì cuộn trong khung và giữ tiêu đề cột. */
function Table({ className, label, ...props }: React.ComponentProps<"table"> & { label: string }) {
  return (
    <div data-slot="table-container" role="region" aria-label={label} tabIndex={0} className="max-h-[560px] w-full overflow-auto rounded-md border bg-card [scrollbar-width:thin]">
      <table data-slot="table" className={cn("w-full border-separate border-spacing-0 text-sm", className)} {...props} />
    </div>
  )
}

function TableHeader(props: React.ComponentProps<"thead">) {
  return <thead data-slot="table-header" {...props} />
}

function TableBody({ className, ...props }: React.ComponentProps<"tbody">) {
  return <tbody data-slot="table-body" className={cn("[&>tr:last-child>td]:border-b-0", className)} {...props} />
}

function TableRow({ className, ...props }: React.ComponentProps<"tr">) {
  return <tr data-slot="table-row" className={cn("transition-colors hover:bg-muted", className)} {...props} />
}

/** `num`: cột số, căn phải và dùng chữ số rộng đều. */
function TableHead({ className, num, ...props }: React.ComponentProps<"th"> & { num?: boolean }) {
  return <th data-slot="table-head" scope="col" className={cn("sticky top-0 h-10 border-b bg-muted px-3 text-left font-semibold", num && "text-right", className)} {...props} />
}

function TableCell({ className, num, ...props }: React.ComponentProps<"td"> & { num?: boolean }) {
  return <td data-slot="table-cell" className={cn("h-11 border-b px-3 py-2", num && "num text-right", className)} {...props} />
}

export { Table, TableHeader, TableBody, TableHead, TableRow, TableCell }

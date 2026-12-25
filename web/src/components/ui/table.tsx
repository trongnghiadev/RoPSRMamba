import * as React from "react"
import { cn } from "cn"

/** `label` đặt tên cho khung cuộn để tới được bằng bàn phím. Đứng riêng thì có khung viền; nằm trong thẻ thì thẻ đã là khung. `tall`: bảng dài, cuộn trong khung và giữ tiêu đề cột. */
function Table({ className, label, tall = false, ...props }: React.ComponentProps<"table"> & { label: string; tall?: boolean }) {
  return (
    <div data-slot="table-container" role="region" aria-label={label} tabIndex={0} className={cn("relative w-full overflow-x-auto rounded-lg border bg-card [scrollbar-width:thin] in-data-[slot=card]:-mx-2 in-data-[slot=card]:w-[calc(100%+1rem)] in-data-[slot=card]:rounded-none in-data-[slot=card]:border-0 in-data-[slot=card]:bg-transparent", tall && "max-h-96 overflow-y-auto")}>
      <table data-slot="table" className={cn("w-full border-separate border-spacing-0 text-sm in-data-[slot=card]:[&_tr>*:first-child]:pl-2 in-data-[slot=card]:[&_tr>*:last-child]:pr-2 in-data-[slot=card]:[&_tbody>tr:last-child>*]:pb-0", className)} {...props} />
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
  return <tr data-slot="table-row" className={cn("transition-colors hover:bg-muted/60 in-data-[slot=card]:hover:bg-transparent", className)} {...props} />
}

/** `num`: cột số, căn phải và dùng chữ số rộng đều. */
function TableHead({ className, num, ...props }: React.ComponentProps<"th"> & { num?: boolean }) {
  return <th data-slot="table-head" scope="col" className={cn("sticky top-0 z-1 h-10 border-b bg-card px-4 text-left align-middle font-medium whitespace-nowrap text-muted-foreground", num && "text-right", className)} {...props} />
}

function TableCell({ className, num, ...props }: React.ComponentProps<"td"> & { num?: boolean }) {
  return <td data-slot="table-cell" className={cn("border-b px-4 py-3 align-middle", num && "num text-right", className)} {...props} />
}

export { Table, TableHeader, TableBody, TableHead, TableRow, TableCell }

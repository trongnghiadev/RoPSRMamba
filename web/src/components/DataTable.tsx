import { useState } from "react";
import { type ColumnDef, getCoreRowModel, getPaginationRowModel, getSortedRowModel, type RowData, useReactTable } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { int } from "@/lib/format";

declare module "@tanstack/react-table" {
  interface ColumnMeta<TData extends RowData, TValue> { num?: boolean; className?: string; hideName?: boolean }
}

export type Column<T> = ColumnDef<T, any>;

const END = "aria-disabled:cursor-default aria-disabled:opacity-60";          // không dùng `disabled`, để người dùng bàn phím không mất chỗ ở trang đầu và trang cuối
const SORT = { asc: ["ascending", ArrowUp], desc: ["descending", ArrowDown] } as const;

/** Bảng sắp xếp được và chia trang. Cột có `accessorFn` thì bấm tiêu đề để sắp xếp; giá trị thiếu (`undefined`) luôn xếp cuối. */
export function DataTable<T>({ label, columns, data, rowId, page = 20 }: { label: string; columns: Column<T>[]; data: T[]; rowId: (row: T) => string; page?: number }) {
  const [pagination, setPagination] = useState({ pageIndex: 0, pageSize: page });
  const last = Math.max(0, Math.ceil(data.length / page) - 1);
  const t = useReactTable({
    data, columns, getRowId: rowId,
    state: { pagination: { ...pagination, pageIndex: Math.min(pagination.pageIndex, last) } },
    onPaginationChange: (change) => setPagination((p) => { const now = { ...p, pageIndex: Math.min(p.pageIndex, last) }; return typeof change === "function" ? change(now) : change; }),
    autoResetPageIndex: false,                       // bảng được đọc lại định kỳ, không kéo người xem về trang đầu
    defaultColumn: { sortUndefined: "last", cell: ({ getValue }) => String(getValue() ?? "—") },
    getCoreRowModel: getCoreRowModel(), getSortedRowModel: getSortedRowModel(), getPaginationRowModel: getPaginationRowModel(),
  });
  const { pageIndex } = t.getState().pagination, rows = t.getRowModel().rows;
  return (
    <div className="space-y-3">
      <Table label={label}>
        <TableHeader><tr>{t.getFlatHeaders().map(({ id, column: c }) => {
          const sorted = c.getIsSorted(), [order, Icon] = sorted ? SORT[sorted] : ["none", ChevronsUpDown] as const, name = String(c.columnDef.header), meta = c.columnDef.meta;
          return (
            <TableHead key={id} num={meta?.num} aria-sort={c.getCanSort() ? order : undefined}>
              {c.getCanSort()
                ? <button type="button" onClick={(e) => { c.getToggleSortingHandler()?.(e); t.setPageIndex(0); }} title="Sắp xếp theo cột này" className="-mx-1 inline-flex min-h-8 items-center gap-1 rounded-sm px-1 text-left hover:text-link pointer-coarse:min-h-11">{name}<Icon aria-hidden="true" className="size-3.5 shrink-0" /></button>
                : meta?.hideName ? <span className="sr-only">{name}</span> : name}
            </TableHead>
          );
        })}</tr></TableHeader>
        <TableBody>{rows.map((r) => (
          <TableRow key={r.id}>{r.getVisibleCells().map((c) => {
            const { cell, meta } = c.column.columnDef;
            // gọi thẳng thay vì dựng thành component, để ô không bị dựng lại (và tải lại ảnh) mỗi lần đọc số mới
            return <TableCell key={c.id} num={meta?.num} className={meta?.className}>{typeof cell === "function" ? (cell(c.getContext()) as React.ReactNode) : cell}</TableCell>;
          })}</TableRow>
        ))}</TableBody>
      </Table>
      {last > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="note" aria-live="polite">Dòng {int(pageIndex * page + 1)} đến {int(Math.min(data.length, (pageIndex + 1) * page))} trên {int(data.length)}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" className={END} aria-disabled={pageIndex === 0} onClick={() => pageIndex > 0 && t.previousPage()}><ChevronLeft aria-hidden="true" />Trang trước</Button>
            <Button variant="outline" size="sm" className={END} aria-disabled={pageIndex === last} onClick={() => pageIndex < last && t.nextPage()}>Trang sau<ChevronRight aria-hidden="true" /></Button>
          </div>
        </div>
      )}
    </div>
  );
}

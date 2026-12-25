import { useState } from "react";
import { type ColumnDef, getCoreRowModel, getPaginationRowModel, getSortedRowModel, type RowData, type SortingFn, useReactTable } from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ChevronsUpDown } from "lucide-react";
import { Pager } from "@/components/Pager";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { int } from "@/lib/format";

declare module "@tanstack/react-table" {
  interface ColumnMeta<TData extends RowData, TValue> { num?: boolean; className?: string; hideName?: boolean }
}

export type Column<T> = ColumnDef<T, any>;

const vi = new Intl.Collator("vi");
/** Sắp xếp tên theo bảng chữ cái tiếng Việt: Đ đứng ngay sau D. */
export const byName: SortingFn<any> = (a, b, id) => vi.compare(a.getValue(id), b.getValue(id));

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
    <div className="space-y-4">
      <Table label={label}>
        <TableHeader><tr>{t.getFlatHeaders().map(({ id, column: c }) => {
          const sorted = c.getIsSorted(), [order, Icon] = sorted ? SORT[sorted] : ["none", ChevronsUpDown] as const, name = String(c.columnDef.header), meta = c.columnDef.meta;
          return (
            <TableHead key={id} num={meta?.num} className={name.length > 24 ? "min-w-44 py-2 whitespace-normal" : undefined} aria-sort={c.getCanSort() ? order : undefined}>
              {c.getCanSort()
                ? <button type="button" onClick={(e) => { c.getToggleSortingHandler()?.(e); t.setPageIndex(0); }} title="Sắp xếp theo cột này" className="-mx-2 inline-flex min-h-8 items-center gap-1.5 rounded-sm px-2 text-left hover:bg-accent hover:text-foreground pointer-coarse:min-h-11">{name}<Icon aria-hidden="true" className="size-4 shrink-0" /></button>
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
      {last > 0 && <Pager label={label} page={pageIndex} last={last} go={t.setPageIndex} text={`Dòng ${int(pageIndex * page + 1)} đến ${int(Math.min(data.length, (pageIndex + 1) * page))} trên ${int(data.length)}`} />}
    </div>
  );
}

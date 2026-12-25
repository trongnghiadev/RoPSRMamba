import { type Permission } from "@/lib/admin";

/** Danh sách quyền bằng tiếng Việt, để người bấm biết chính xác điều gì đổi. */
export function Names({ of, all }: { of: string[]; all: Permission[] }) {
  return <ul className="list-disc space-y-1 pl-5">{of.map((n) => <li key={n}>{all.find((p) => p.name === n)?.description ?? n} <span className="note">({n})</span></li>)}</ul>;
}

/** Phần thêm và phần mất, dùng trong hộp hỏi lại. */
export function Diff({ added, removed, all, gain, lose }: { added: string[]; removed: string[]; all: Permission[]; gain: string; lose: string }) {
  return (
    <>
      {added.length > 0 && <div><p className="font-semibold">{gain}</p><Names of={added} all={all} /></div>}
      {removed.length > 0 && <div><p className="font-semibold">{lose}</p><Names of={removed} all={all} /></div>}
    </>
  );
}

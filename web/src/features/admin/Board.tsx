import { useCallback, useState } from "react";
import { Loading, PageHead } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { Card } from "@/components/Glass";
import { clock } from "@/lib/format";
import { PAGES } from "@/lib/pages";
import { usePoll } from "@/lib/poll";
import type { Me } from "@/lib/session";

type Href = (typeof PAGES)[number]["href"];
type Props<T> = { href: Href; path: string; every?: number; title?: string; about?: React.ReactNode; back?: React.ReactNode; side?: (data: T | null) => React.ReactNode; children: (data: T, reload: () => void, me: Me) => React.ReactNode };

/** Khung của một trang quản trị: kiểm quyền, đọc số, báo lỗi mà vẫn giữ số cũ. `every`: số giây giữa hai lần đọc. */
export const Board = <T,>(props: Props<T>) => <Gate href={props.href}>{(me) => <Read {...props} me={me} />}</Gate>;

function Read<T>({ href, path, every = 60, title, about, back, side, children, me }: Props<T> & { me: Me }) {
  const [turn, setTurn] = useState(0);
  const { data, at, error } = usePoll<T>(path, every, turn);
  const reload = useCallback(() => setTurn((n) => n + 1), []);
  const page = PAGES.find((p) => p.href === href)!;
  return (
    <>
      <PageHead title={title ?? page.name} about={about ?? page.about} back={back} side={side?.(data)} />
      {error ? <div className="mb-6"><Problem error={error} />{data ? <p className="mt-2">Số bên dưới là lần đọc được gần nhất.</p> : null}</div> : null}
      {!data && !error && <Loading className="h-96" />}
      {data ? <div className={error ? "space-y-4 opacity-85" : "space-y-4"}>{children(data, reload, me)}{at && !error ? <p className="note">Đọc lúc {clock(at)}, tự đọc lại mỗi {every === 60 ? "phút" : `${every} giây`}.</p> : null}</div> : null}
    </>
  );
}

/** Thẻ một con số: tên, số, giải thích, rồi trạng thái. `mark`: nguồn gốc của số, đứng ngay sau số. */
export function Stat({ turn, name, icon, value, mark, unit, children }: { turn: number; name: string; icon?: React.ReactNode; value: React.ReactNode; mark?: React.ReactNode; unit: React.ReactNode; children?: React.ReactNode }) {
  return (
    <Card turn={turn} className="flex w-full flex-col gap-3">
      <h2 className="flex items-center gap-3">{icon}{name}</h2>
      <div><p className="flex flex-wrap items-baseline gap-x-2.5"><span className="num value text-[2rem] [overflow-wrap:anywhere]">{value}</span>{mark}</p><p className="note mt-1.5">{unit}</p></div>
      {children && <div className="mt-auto flex flex-wrap gap-2">{children}</div>}
    </Card>
  );
}

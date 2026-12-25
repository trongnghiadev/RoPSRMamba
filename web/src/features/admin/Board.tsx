import { useCallback, useState } from "react";
import { Loading, PageHead } from "@/components/Common";
import { Gate, Problem } from "@/components/Gate";
import { clock } from "@/lib/format";
import { PAGES } from "@/lib/pages";
import { usePoll } from "@/lib/poll";
import type { Me } from "@/lib/session";

type Href = (typeof PAGES)[number]["href"];
type Props<T> = { href: Href; path: string; every?: number; title?: string | ((data: T | null) => string | undefined); about?: React.ReactNode; back?: React.ReactNode; side?: (data: T | null) => React.ReactNode; children: (data: T, reload: () => void, me: Me) => React.ReactNode };

/** Khung của một trang quản trị: kiểm quyền, đọc số, báo lỗi mà vẫn giữ số cũ. `every`: số giây giữa hai lần đọc. */
export const Board = <T,>(props: Props<T>) => <Gate href={props.href}>{(me) => <Read {...props} me={me} />}</Gate>;

function Read<T>({ href, path, every = 60, title, about, back, side, children, me }: Props<T> & { me: Me }) {
  const [turn, setTurn] = useState(0);
  const { data, at, error } = usePoll<T>(path, every, turn);
  const reload = useCallback(() => setTurn((n) => n + 1), []);
  const page = PAGES.find((p) => p.href === href)!;
  return (
    <>
      <PageHead title={(typeof title === "function" ? title(data) : title) ?? page.name} about={about ?? page.about} back={back} side={side?.(data)} />
      {error ? <div className="mb-6"><Problem error={error} />{data ? <p className="mt-2">Số bên dưới là lần đọc được gần nhất.</p> : null}</div> : null}
      {!data && !error && <Loading className="h-96" />}
      {data ? <div className={error ? "space-y-6 opacity-85" : "space-y-6"}>{children(data, reload, me)}{at && !error ? <p className="note">Đọc lúc {clock(at)}, tự đọc lại mỗi {every === 60 ? "phút" : `${every} giây`}.</p> : null}</div> : null}
    </>
  );
}

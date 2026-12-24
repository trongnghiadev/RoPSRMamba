import { useEffect, useState } from "react";
import { ApiError, request } from "./api";

/** Đọc lại `path` mỗi `every` giây khi thẻ đang hiện, và đọc lại ngay khi `turn` đổi. Lỗi thì giữ số cũ và thử lại sau 10 giây; hết quyền hay hết phiên thì dừng. */
export function usePoll<T>(path: string, every: number, turn = 0) {
  const [data, setData] = useState<T | null>(null);
  const [at, setAt] = useState<number | null>(null);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    const stop = new AbortController();
    async function tick() {
      let wait = every * 1000;
      if (!document.hidden) {
        try {
          const d = await request<T>(path, { signal: stop.signal });
          if (stop.signal.aborted) return;
          setData(d);
          setAt(Date.now() / 1000);
          setError(null);
        } catch (e) {
          if (stop.signal.aborted) return;
          setError(e);
          wait = e instanceof ApiError && (e.status === 403 || e.status === 401) ? 0 : 10000;
        }
      }
      if (wait) timer = setTimeout(tick, wait);
    }
    tick();
    return () => { stop.abort(); clearTimeout(timer); };
  }, [path, every, turn]);

  return { data, at, error };
}

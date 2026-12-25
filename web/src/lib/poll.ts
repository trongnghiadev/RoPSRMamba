import { useEffect, useRef } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError, request } from "./api";

const denied = (e: unknown) => e instanceof ApiError && (e.status === 403 || e.status === 401);
type Seen<T> = { data: T | null; at: number | null; error: unknown };

/** Đọc lại `path` mỗi `every` giây khi thẻ đang hiện, và đọc lại ngay khi `every` hay `turn` đổi. Lỗi thì giữ số cũ, kể cả số của đường dẫn trước, và thử lại sau 10 giây; hết quyền hay hết phiên thì dừng. */
export function usePoll<T>(path: string, every: number, turn = 0): Seen<T> {
  const { status, data, error, dataUpdatedAt, refetch } = useQuery<T>({
    queryKey: ["poll", path, turn],
    queryFn: ({ signal }) => request<T>(path, { signal }),
    refetchOnWindowFocus: (q) => (denied(q.state.error) ? false : "always"),          // quay lại thẻ thì đọc ngay, không chờ hết nhịp
    refetchInterval: (q) => (q.state.error ? (denied(q.state.error) ? false : 10_000) : every * 1000),
  });
  // Query chỉ đặt lại đồng hồ khi nhịp đổi. Gửi ảnh xong nhanh thì nhịp về 30 giây, không đọc ngay là bảng đứng yên nửa phút.
  const pace = useRef(every);
  useEffect(() => {
    if (pace.current === every) return;
    pace.current = every;
    refetch();
  }, [every, refetch]);
  const seen = useRef<Seen<T>>({ data: null, at: null, error: null });
  if (status === "success") seen.current = { data, at: dataUpdatedAt / 1000, error: null };
  if (status === "error") seen.current = { ...seen.current, error };
  return seen.current;
}

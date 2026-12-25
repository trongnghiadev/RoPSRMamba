import { QueryClient } from "@tanstack/react-query";

/** Không giữ số liệu của trang đã rời: đường dẫn ảnh chỉ sống vài phút, và máy có thể dùng chung. API chạy cả khi máy mất mạng ngoài. */
export const newClient = () => new QueryClient({
  defaultOptions: { queries: { retry: false, gcTime: 0, staleTime: Infinity, refetchOnWindowFocus: false, refetchOnReconnect: false, networkMode: "always" } },
});

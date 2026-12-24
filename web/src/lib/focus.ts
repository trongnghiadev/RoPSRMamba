import { useRef } from "react";

/** Hộp thoại mở bằng phím tắt hay bằng nút nằm ngoài Radix không tự trả tiêu điểm. Đóng thì về chỗ cũ, trừ khi trang mới đã nhận tiêu điểm. */
export function useReturnFocus() {
  const before = useRef<HTMLElement | null>(null);
  return {
    onOpenAutoFocus: () => { before.current = document.activeElement as HTMLElement | null; },
    onCloseAutoFocus: (e: Event) => {
      e.preventDefault();
      if (document.activeElement === document.body && before.current?.isConnected) before.current.focus();
    },
  };
}

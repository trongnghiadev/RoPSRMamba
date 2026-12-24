import { useEffect, useRef, useState } from "react";

/** Bề rộng thật của khung chứa, để hình vẽ theo đúng số điểm ảnh và chữ trong hình không co lại. Không nhỏ hơn `least`; hẹp hơn nữa thì khung cuộn ngang. */
export function useWidth<T extends HTMLElement = HTMLDivElement>(start: number, least = 0) {
  const box = useRef<T>(null);
  const [width, setWidth] = useState(start);
  useEffect(() => {
    if (!box.current || !window.ResizeObserver) return;
    const o = new ResizeObserver(([e]) => { if (e.contentRect.width) setWidth(Math.max(least, Math.round(e.contentRect.width))); });
    o.observe(box.current);
    return () => o.disconnect();
  }, [least]);
  return [box, width] as const;
}

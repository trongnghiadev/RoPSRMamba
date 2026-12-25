import { useEffect, useState } from "react";
import { Link as RouterLink, useNavigate } from "@tanstack/react-router";

const parts = (href: string) => { const [to, query] = href.split("?"); return { to, search: Object.fromEntries(new URLSearchParams(query)) }; };

/** Liên kết trong trang web, viết như địa chỉ thường: `/image/?id=…`. */
export function Link({ href, ...props }: { href: string; replace?: boolean } & Omit<React.ComponentProps<"a">, "href">) {
  return <RouterLink {...parts(href)} activeOptions={{ exact: true }} {...props} />;
}

/** Chuyển ngay sang địa chỉ khác, đúng một lần, và không để địa chỉ cũ lại trong lịch sử. */
export function Go({ href }: { href: string }) {
  const navigate = useNavigate();
  const [target] = useState(href);
  useEffect(() => { navigate({ ...parts(target), replace: true }); }, [navigate, target]);
  return null;
}

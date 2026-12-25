import { Link as RouterLink } from "@tanstack/react-router";

/** Liên kết trong trang web, viết như địa chỉ thường: `/image/?id=…`. */
export function Link({ href, ...props }: { href: string } & Omit<React.ComponentProps<"a">, "href">) {
  const [to, query] = href.split("?");
  return <RouterLink to={to} search={Object.fromEntries(new URLSearchParams(query))} activeOptions={{ exact: true }} {...props} />;
}

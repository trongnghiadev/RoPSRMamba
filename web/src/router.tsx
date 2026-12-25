import { createRootRoute, createRoute, createRouter, lazyRouteComponent, Outlet, type RouterHistory } from "@tanstack/react-router";
import { Loading, Notice, PageHead } from "@/components/Common";
import { Shell } from "@/components/layout/Shell";
import { Link } from "@/components/Link";
import { Button } from "@/components/ui/button";
import { SessionProvider } from "@/lib/session";

const Lost = () => (
  <>
    <PageHead title="Không có trang này" />
    <Notice>Địa chỉ có thể đã gõ sai. Chọn một trang ở menu hoặc về trang chính.</Notice>
    <Button asChild className="mt-4"><Link href="/">Về trang chính</Link></Button>
  </>
);

const Broken = () => (
  <>
    <PageHead title="Trang bị lỗi" />
    <Notice kind="error">Không mở được trang này. Có thể web vừa được cập nhật hoặc mạng bị ngắt.</Notice>
    <Button className="mt-4" onClick={() => location.reload()}>Tải lại trang</Button>
  </>
);

const root = createRootRoute({ component: () => <SessionProvider><Shell><Outlet /></Shell></SessionProvider>, notFoundComponent: Lost });

// mỗi trang là một tệp riêng, chỉ tải khi mở
const page = (path: string, load: () => Promise<{ default: React.ComponentType }>) => createRoute({ getParentRoute: () => root, path, component: lazyRouteComponent(load) });
const routes = [
  page("/", () => import("@/features/home")),
  page("/sign-in", () => import("@/features/sign-in")),
  page("/upload", () => import("@/features/upload")),
  page("/explore", () => import("@/features/explore")),
  page("/timeline", () => import("@/features/timeline")),
  page("/image", () => import("@/features/image")),
  page("/live", () => import("@/features/live")),
  page("/drift", () => import("@/features/drift")),
  page("/shared", () => import("@/features/shared")),
  page("/admin/system", () => import("@/features/admin/System")),
  page("/admin/jobs", () => import("@/features/admin/Jobs")),
  page("/admin/data", () => import("@/features/admin/Data")),
  page("/admin/pipeline", () => import("@/features/admin/Pipeline")),
  page("/admin/models", () => import("@/features/admin/Models")),
  page("/admin/users", () => import("@/features/admin/Users")),
  page("/admin/orgs", () => import("@/features/admin/Orgs")),
  page("/admin/security", () => import("@/features/admin/Security")),
  page("/admin/audit", () => import("@/features/admin/Audit")),
];

/** Tham số trên địa chỉ luôn là chữ: mã ảnh hay mã ca toàn chữ số không bị đổi thành số. */
export const plainSearch = {
  parseSearch: (s: string) => Object.fromEntries(new URLSearchParams(s)),
  stringifySearch: (o: Record<string, unknown>) => { const q = new URLSearchParams(Object.entries(o).filter(([, v]) => v !== undefined).map(([k, v]) => [k, String(v)])).toString(); return q && `?${q}`; },
};

export const makeRouter = (history?: RouterHistory) => createRouter({
  routeTree: root.addChildren(routes), history, ...plainSearch,
  // chỉ khi sang trang khác; đổi tham số trong cùng một trang thì không mờ đi (trình duyệt chưa hỗ trợ kiểu chuyển cảnh thì vẫn mờ)
  defaultViewTransition: { types: ({ fromLocation, pathChanged }) => (fromLocation && pathChanged ? ["page"] : false) },
  trailingSlash: "always", scrollRestoration: true, defaultPreload: "intent", defaultPendingComponent: () => <Loading className="h-96" />, defaultErrorComponent: Broken,
});

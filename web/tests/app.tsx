import { render } from "@testing-library/react";
import { createRootRoute, createRouter, RouterProvider } from "@tanstack/react-router";
import { SessionProvider } from "@/lib/session";
import { makeRouter, plainSearch } from "@/router";

/** Cả trang web, mở ở địa chỉ hiện tại của cửa sổ. */
export const renderApp = () => render(<RouterProvider router={makeRouter()} />);

/** Một trang đứng riêng, không có khung, để kiểm nội dung của chính nó. */
export const renderPage = (page: React.ReactElement) =>
  render(<RouterProvider router={createRouter({ routeTree: createRootRoute({ component: () => <SessionProvider>{page}</SessionProvider> }), ...plainSearch })} />);

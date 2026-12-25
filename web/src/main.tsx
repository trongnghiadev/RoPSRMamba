import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "@tanstack/react-router";
import { followSystem } from "@/lib/theme";
import { makeRouter } from "./router";
import "./styles/index.css";

followSystem();
createRoot(document.getElementById("root")!).render(<StrictMode><RouterProvider router={makeRouter()} /></StrictMode>);

import type { Metadata } from "next";
import { Shell } from "@/components/Shell";
import { SessionProvider } from "@/lib/session";
import "./globals.css";

export const metadata: Metadata = { title: "ROP", description: "Theo dõi suy luận ROP, dòng thời gian bệnh nhân và thống kê chung" };

export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="vi">
      <body>
        <SessionProvider><Shell>{children}</Shell></SessionProvider>
      </body>
    </html>
  );
}

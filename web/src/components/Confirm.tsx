import { useRef, useState } from "react";
import { Problem } from "@/components/Gate";
import { AlertDialog, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogTitle, AlertDialogTrigger } from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";

type Props = { title: string; about: React.ReactNode; yes: string; run: () => Promise<unknown>; done: () => void; children: React.ReactNode } & Omit<React.ComponentProps<typeof Button>, "title" | "about" | "children" | "onClick">;

/** Nút của một việc có hậu quả: hỏi lại, nói rõ việc gì sẽ đổi, rồi mới làm. Lỗi thì hộp vẫn mở và nói lý do. Câu hỏi và việc sẽ làm giữ nguyên từ lúc mở hộp, dù số trên trang đổi. `children` là chữ trên nút. */
export function Confirm({ title, about, yes, run, done, children, ...button }: Props) {
  const [open, setOpen] = useState(false);
  const [asked, setAsked] = useState({ title, about, yes, run });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const did = useRef(false);
  const go = async () => {
    setBusy(true);
    setError(null);
    try {
      await asked.run();
      did.current = true;
      setOpen(false);
      done();
    } catch (e) {
      setError(e);
    }
    setBusy(false);
  };
  return (
    <AlertDialog open={open} onOpenChange={(o) => { if (busy) return; if (o) setAsked({ title, about, yes, run }); setOpen(o); setError(null); }}>
      <AlertDialogTrigger asChild><Button variant="outline" {...button}>{children}</Button></AlertDialogTrigger>
      <AlertDialogContent onCloseAutoFocus={(e) => {          // làm xong thì nút đã mở hộp thường bị tắt hoặc biến mất, nên về đầu nội dung
        if (!did.current) return;
        did.current = false;
        e.preventDefault();
        document.getElementById("main")?.focus({ preventScroll: true });
      }}>
        <AlertDialogTitle>{asked.title}</AlertDialogTitle>
        <AlertDialogDescription asChild><div className="space-y-3">{asked.about}</div></AlertDialogDescription>
        {error ? <Problem error={error} /> : null}
        <div className="flex flex-wrap justify-end gap-3">
          <AlertDialogCancel asChild><Button variant="outline" disabled={busy}>Không đổi</Button></AlertDialogCancel>
          <Button disabled={busy} onClick={go}>{busy ? "Đang làm…" : asked.yes}</Button>
        </div>
      </AlertDialogContent>
    </AlertDialog>
  );
}

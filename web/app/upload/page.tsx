"use client";
import { useCallback, useState } from "react";
import { Notice, PageHead } from "@/components/Common";
import { Gate } from "@/components/Gate";
import { RecentUploads } from "@/components/RecentUploads";
import { UploadForm } from "@/components/UploadForm";
import { allowed, IMAGE_PAGE } from "@/lib/pages";

export default function Page() {
  return <Gate href="/upload/">{(me) => me.org_id ? <Uploads key={me.id} org={me.org_id} permissions={me.permissions} /> : <Notice>Tài khoản này không thuộc đơn vị nào.</Notice>}</Gate>;
}

function Uploads({ org, permissions }: { org: string; permissions: string[] }) {
  const [sending, setSending] = useState(false);
  const [names, setNames] = useState<Record<string, string>>({});          // tên tệp chỉ giữ trong trang này, không gửi lên
  const [lost, setLost] = useState<string[]>([]);          // ảnh gửi hỏng: vẫn nằm ở danh sách trên nên không hiện là đang xử lý
  const failed = useCallback((id: string) => setLost((l) => [...l, id]), []);
  const named = useCallback((id: string, name: string) => setNames((n) => ({ ...n, [id]: name })), []);
  return (
    <>
      <PageHead title="Tải ảnh" about="Tải ảnh đáy mắt của đơn vị lên. Dự đoán lần đầu tự chạy khi trang này đang mở." />
      <UploadForm org={org} cases={allowed(["CASE_READ", "CASE_UPDATE"], permissions)} onSending={setSending} onNamed={named} onFailed={failed} />
      <RecentUploads sending={sending} names={names} hidden={lost} open={allowed(IMAGE_PAGE.needs, permissions)} cases={allowed(["CASE_READ"], permissions)} />
    </>
  );
}

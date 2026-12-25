export const MAX_BYTES = 25 * 1024 * 1024, MAX_FILES = 100;
const LINKS = 10, AT_ONCE = 3;          // đường dẫn ghi chỉ sống 5 phút nên xin từng đợt nhỏ, ngay trước khi gửi

export type Upload = {
  upload_id: string; image_id: string; at: number; state: "waiting" | "lost" | "rejected" | "ready" | "excluded" | "not_added"; reason: string | null;
  eye: string | null; case_code: string | null; existed: boolean; prediction: "done" | "running" | "failed" | "none" | "unavailable" | null; thumb: string | null;
};
export type Link = { upload_id: string; url: string; headers: Record<string, string> };
export type Checked = { type: string; sha256: string } | { problem: string };

/** Định dạng theo vài byte đầu, cùng luật với ingest; không tin đuôi tệp. */
export function sniff(b: Uint8Array): string | null {
  const starts = (...x: number[]) => x.every((v, i) => b[i] === v);
  if (starts(0xff, 0xd8, 0xff)) return "image/jpeg";
  if (starts(0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a)) return "image/png";
  if (starts(0x49, 0x49, 0x2a, 0x00) || starts(0x4d, 0x4d, 0x00, 0x2a)) return "image/tiff";
  return null;
}

/** Kiểm trước khi gửi. Máy chủ vẫn kiểm lại, kể cả việc ảnh có giải mã được hay không. */
export async function check(file: File): Promise<Checked> {
  if (file.size === 0) return { problem: "Tệp trống." };
  if (file.size > MAX_BYTES) return { problem: "Tệp lớn hơn 25 MB." };
  try {
    const data = await file.arrayBuffer();
    const type = sniff(new Uint8Array(data, 0, Math.min(8, data.byteLength)));
    if (!type) return { problem: "Không phải ảnh JPG, PNG hay TIFF." };
    if (!globalThis.crypto?.subtle) return { problem: "Trình duyệt chỉ cho tải ảnh khi trang mở bằng https hoặc localhost." };
    const sha = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
    return { type, sha256: [...sha].map((x) => x.toString(16).padStart(2, "0")).join("") };
  } catch {
    return { problem: "Không đọc được tệp này trên máy." };
  }
}

/** Gửi lần lượt từng đợt. `links` xin đường dẫn cho một đợt; hỏng thì dừng hẳn. `put` hỏng thì chỉ ảnh đó hỏng. */
export async function sendAll<T>(rows: T[], links: (part: T[]) => Promise<Link[]>, put: (row: T, link: Link) => Promise<void>, signal: AbortSignal) {
  for (let i = 0; i < rows.length && !signal.aborted; i += LINKS) {
    const part = rows.slice(i, i + LINKS), got = await links(part);
    let next = 0;
    await Promise.all(Array.from({ length: Math.min(AT_ONCE, part.length) }, async () => {
      while (next < part.length && !signal.aborted) {
        const n = next++;
        await put(part[n], got[n]);
      }
    }));
  }
}

type Look = { kind: "neutral" | "waiting" | "success" | "warning" | "error"; text: string; busy?: boolean };

const REASONS: Record<string, string> = {
  not_image: "Tệp không phải ảnh JPG, PNG hay TIFF.",
  too_big: "Tệp lớn hơn 25 MB.",
  damaged: "Ảnh bị hỏng hoặc thiếu dữ liệu. Xuất lại từ máy chụp rồi tải lên.",
  unsupported: "Kiểu ảnh này chưa hỗ trợ, ví dụ TIFF nhiều trang hoặc nén mất dữ liệu. Xuất ra PNG hoặc JPG rồi tải lên.",
};

export function stateLook(u: Upload): Look {
  switch (u.state) {
    case "waiting": return { kind: "waiting", text: "Đang xử lý", busy: true };
    case "ready": return { kind: "success", text: u.existed ? "Ảnh này đã có từ trước, giữ nguyên ca và mắt cũ" : "Đã nhận" };
    case "excluded": return { kind: "warning", text: "Đã nhận nhưng đang bị loại khỏi danh sách dùng được" };
    case "rejected": return { kind: "error", text: `Không nhận. ${REASONS[u.reason ?? ""] ?? REASONS.damaged}` };
    case "lost": return { kind: "error", text: "Sau 15 phút vẫn chưa thấy ảnh. Hãy tải lại." };
    case "not_added": return { kind: "error", text: "Không thêm được ảnh vào đơn vị của bạn. Hãy báo quản trị hệ thống." };
  }
}

export function predictionLook(u: Upload): Look | null {
  switch (u.prediction) {
    case "done": return { kind: "success", text: "Đã có" };
    case "running": return { kind: "waiting", text: "Đang chạy", busy: true };
    case "failed": return { kind: "error", text: "Bị lỗi" };
    case "none": return { kind: "waiting", text: "Chưa chạy" };
    case "unavailable": return { kind: "neutral", text: "Chưa có mô hình để chạy" };
    default: return null;
  }
}

/** Nhóm của một ảnh trong bảng: đang chờ (đang xử lý, chưa chạy, hoặc chưa có mô hình), cần người xem lại, hay đã xong. */
export type Stage = "wait" | "look" | "done";
export function stage(u: Upload): Stage {
  if (pending(u) || (u.state === "ready" && (u.prediction === "none" || u.prediction === "unavailable"))) return "wait";
  return u.state === "ready" && u.prediction === "done" ? "done" : "look";
}

export const pending = (u: Upload) => u.state === "waiting" || u.prediction === "running";
export const megabytes = (n: number) => (n < 104858 ? "< 0,1 MB" : `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 1 }).format(n / 1048576)} MB`);

export const BASE = import.meta.env.VITE_API_BASE ?? "/api";

export class ApiError extends Error {
  constructor(public status: number, public code: string) {
    super(code);
  }
}

/** `idToken`, `leave`: chỉ có khi đăng nhập bằng Cognito, để xin lại token và để đăng xuất. */
export type Session = { userId: string; token: string; idToken?: string; leave?: string };

const KEY = "rop.session";

// sessionStorage: đóng thẻ là mất, không để token lại trên máy dùng chung
export function loadSession(): Session | null {
  try {
    const s = JSON.parse(sessionStorage.getItem(KEY) ?? "null");
    return s && typeof s.userId === "string" && typeof s.token === "string" ? s : null;
  } catch {
    return null;
  }
}

export function saveSession(s: Session | null) {
  if (s) sessionStorage.setItem(KEY, JSON.stringify(s));
  else sessionStorage.removeItem(KEY);
}

async function call(path: string, init: RequestInit = {}) {
  let r: Response;
  try {
    r = await fetch(BASE + path, { cache: "no-store", ...init });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "network");
  }
  const body = await r.json().catch(() => null);
  if (init.signal?.aborted) throw new DOMException("đã hủy", "AbortError");
  if (!r.ok) throw new ApiError(r.status, typeof body?.detail === "string" ? body.detail : `http_${r.status}`);
  return body;
}

/** Đường dẫn tạm: S3 trả địa chỉ đầy đủ, API trên máy trả đường dẫn của chính nó. */
export const fileUrl = (u: string) => (u.startsWith("/") ? BASE + u : u);

export type DevUser = { id: string; name: string; org_id: string | null; roles: string[]; permissions: string[] };

export const devUsers = (): Promise<DevUser[]> => call("/dev/users");

export const mint = async (userId: string): Promise<Session> => {
  const { token } = await call("/dev/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ user_id: userId }) });
  return { userId, token };
};

export type SignInMode = { mode: "dev" | "off" } | { mode: "cognito"; client_id: string; domain: string };

export const signInMode = (): Promise<SignInMode> => call("/auth/config");

/** Đổi ID token của Cognito lấy token của API. API Gateway từ chối ID token hết hạn trước khi tới API, nên lỗi đó không có mã riêng. */
export const exchange = async (idToken: string): Promise<Session> => {
  try {
    const { token, user_id } = await call("/auth/token", { method: "POST", headers: { Authorization: `Bearer ${idToken}` } });
    return { userId: user_id, token, idToken };
  } catch (e) {
    throw e instanceof ApiError && e.code === "http_401" ? new ApiError(401, "session_expired") : e;
  }
};

const again = async (s: Session): Promise<Session> => (s.idToken ? { ...s, ...(await exchange(s.idToken)) } : mint(s.userId));

export const RENEWED = "rop:renewed";
let renewing: { old: string; next: Promise<Session> } | null = null;

/** Các yêu cầu cùng hỏng vì một token chỉ xin lại một lần. Đã đăng xuất hay đổi người trong lúc chờ thì bỏ token mới. */
async function renew(s: Session): Promise<Session> {
  const now = loadSession();
  if (now?.userId === s.userId && now.token !== s.token) return now;
  if (renewing?.old !== s.token) renewing = { old: s.token, next: again(s) };
  const mine = renewing;
  try {
    const next = await mine.next;
    const current = loadSession();
    if (current?.userId !== s.userId) throw new ApiError(401, "signed_out");
    if (current.token === s.token) {
      saveSession(next);
      window.dispatchEvent(new Event(RENEWED));        // quyền có thể đã đổi: đọc lại /me
    }
    return next;
  } catch (e) {
    throw e instanceof ApiError && e.status === 404 ? new ApiError(401, "user_disabled") : e;
  } finally {
    if (renewing === mine) renewing = null;
  }
}

/** Token sống 15 phút, hoặc mất hiệu lực khi quyền đổi: xin token mới đúng một lần rồi gọi lại. */
export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const s = loadSession();
  if (!s) throw new ApiError(401, "signed_out");
  const go = (token: string) => call(path, { ...init, headers: { ...init.headers, Authorization: `Bearer ${token}` } });
  try {
    return await go(s.token);
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 401 || e.code === "user_disabled" || e.code === "org_locked") throw e;
    return go((await renew(s)).token);
  }
}

/** Gửi một thay đổi kèm nội dung JSON. */
export const send = <T,>(method: "POST" | "PATCH", path: string, body: unknown = {}) => request<T>(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

// cổng 8000 chỉ có nghĩa với người đang chạy cả hệ thống trên máy mình
const CHECK = ["localhost", "127.0.0.1"].includes(location.hostname) ? "Kiểm tra API đang chạy ở cổng 8000" : "Thử lại sau ít phút";

const MESSAGES: Record<string, string> = {
  network: `Không kết nối được API. ${CHECK}.`,
  signed_out: "Bạn chưa đăng nhập.",
  invalid_token: "Phiên đăng nhập không hợp lệ. Hãy đăng nhập lại.",
  session_expired: "Phiên đăng nhập đã hết hạn. Hãy đăng nhập lại.",
  sign_in_interrupted: "Lần đăng nhập vừa rồi chưa xong. Bấm Đăng nhập để thử lại.",
  user_disabled: "Tài khoản này đã bị khóa.",
  org_locked: "Đơn vị của tài khoản này đang bị khóa.",
  missing_permission: "Tài khoản này không có quyền xem mục này.",
  rate_limited: "Bạn gọi quá nhiều lần trong một phút. Chờ một chút rồi thử lại.",
  not_found: "Không tìm thấy trong đơn vị của bạn.",
  live_unavailable: "Không đọc được số theo dõi vì Redis đang lỗi hoặc chưa bật.",
  privacy_budget_exhausted: "Ngân sách ε còn lại không đủ cho bảng này. Ngân sách được cấp lại vào đầu tháng sau (giờ UTC).",
  case_not_found: "Không tìm thấy ca khám này trong đơn vị của bạn. Chọn ca khác rồi gửi lại.",
  no_prediction: "Ảnh này chưa có dự đoán của mô hình đang dùng.",
  no_active_model: "Chưa có mô hình nào đang dùng.",
  model_not_servable: "Mô hình đang dùng là bản giả lập nên không chạy được.",
  queue_unavailable: "Không gửi được yêu cầu vì hàng đợi suy luận chưa bật.",
  storage_unavailable: "Kho tệp chưa bật nên không đọc hay gửi ảnh được.",
  no_vector: "Ảnh này chưa có vector đặc trưng nên không tìm được ảnh tương tự.",
  search_busy: "Đang có nhiều lượt tìm cùng lúc. Chờ vài giây rồi thử lại.",
  query_in_progress: "Một câu hỏi khác của bạn đang chạy. Chờ xong rồi thử lại.",
  self_change: "Bạn không đổi được quyền hay trạng thái của chính mình.",
  role_not_assignable: "Vai trò này không gán được ở đây. Mỗi tài khoản cần ít nhất một vai trò của đơn vị.",
  grant_outside_org_grantable: "Quyền này không cấp thêm hay gỡ được ở đây.",
  grant_bits_not_held: "Bạn chỉ cấp thêm được quyền mà chính bạn đang có.",
  system_account: "Quyền của quản trị hệ thống không đổi được trên trang web.",
  feature_not_allowed: "Tính năng này chỉ dành cho quản trị hệ thống, không bật cho đơn vị được.",
  concurrent_change: "Vừa có người khác sửa mục này. Tải lại trang để xem số mới rồi sửa lại.",
  account_invited: "Tài khoản này chưa được chủ của nó kích hoạt, nên chưa khóa hay mở được.",
  job_changed: "Job đã chuyển sang trạng thái khác nên không làm được việc này nữa.",
  simulated_job: "Job giả lập không hủy hay chạy lại được.",
  same_person: "Người tải mô hình lên không được tự kích hoạt. Cần một quản trị khác.",
  uploader_unknown: "Không biết ai đã tải mô hình này lên nên không kích hoạt được.",
  registry_changed: "Vừa có người khác đổi mô hình đang dùng. Tải lại trang rồi xem lại.",
  already_active: "Mô hình này đang được dùng rồi.",
  activation_in_progress: "Một người khác đang kích hoạt mô hình. Chờ một chút rồi thử lại.",
  not_enough_orgs: "Chưa đủ 3 đơn vị đồng ý chia sẻ số liệu gộp.",
};

export function message(e: unknown): string {
  if (!(e instanceof ApiError)) return "Có lỗi ngoài dự kiến. Tải lại trang để thử lại.";
  return MESSAGES[e.code] ?? (e.status >= 500 ? `API không trả lời được. ${CHECK}.` : `API từ chối yêu cầu (${e.code}).`);
}

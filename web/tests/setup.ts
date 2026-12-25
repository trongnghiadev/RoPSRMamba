import { configure } from "@testing-library/dom";

// jsdom không có các hàm này của trình duyệt; menu và hộp tìm nhanh cần tới
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} };
if (typeof Element !== "undefined") {
  Element.prototype.scrollIntoView ??= () => {};
  Element.prototype.hasPointerCapture ??= () => false;
  window.scrollTo = () => {};
}
// mỗi trang là một tệp tải riêng, máy bận thì 1 giây mặc định không đủ
configure({ asyncUtilTimeout: 4000 });

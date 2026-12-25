// jsdom không có các hàm này của trình duyệt; menu và hộp tìm nhanh cần tới
globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} };
if (typeof Element !== "undefined") {
  Element.prototype.scrollIntoView ??= () => {};
  Element.prototype.hasPointerCapture ??= () => false;
  window.scrollTo = () => {};
}
export {};

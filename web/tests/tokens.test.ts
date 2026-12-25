import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "vitest";

const read = (p: string) => readFileSync(p, "utf8");
const [first, night] = read("src/styles/tokens.css").split(".dark {");
const names = (css: string): Record<string, string> => Object.fromEntries([...css.matchAll(/--color-([\w-]+):\s*(#[0-9a-f]{6});/g)].map((m) => [m[1], m[2]]));
const token = names(first), dark = { ...token, ...names(night) };
const MODES = [["sáng", token], ["tối", dark]] as const;
const linear = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((c) => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
const light = (hex: string) => { const [r, g, b] = linear(hex); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
const color = (name: string, of = token) => { if (!of[name]) throw new Error(`không có token ${name}`); return of[name]; };
const contrast = (a: string, b: string, of = token) => { const [x, y] = [light(color(a, of)), light(color(b, of))].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05); };

const TEXT = [
  ...["background", "card", "popover", "muted", "accent", "sidebar", "sidebar-accent", "sea-1", "sea-2", "success-soft", "warning-soft", "error-soft"].map((b) => ["foreground", b]),
  ...["background", "card", "popover", "muted", "accent", "sidebar", "sea-1", "sea-2"].map((b) => ["muted-foreground", b]),
  ...["background", "card", "muted", "sea-1", "sea-2", "warning-soft", "error-soft"].map((b) => ["link", b]),
  ...["primary", "primary-hover", "primary-active"].map((b) => ["primary-foreground", b]),
  ["card-foreground", "card"], ["popover-foreground", "popover"], ["secondary-foreground", "secondary"], ["accent-foreground", "accent"],
  ["sidebar-foreground", "sidebar"], ["sidebar-accent-foreground", "sidebar-accent"],
  ["success", "success-soft"], ["warning", "warning-soft"], ["error", "error-soft"], ["error", "background"], ["error", "card"], ["success", "card"], ["warning", "card"], ["neutral", "card"],
  ...["cyan", "ocean", "sky", "coral"].flatMap((n) => [["ink", `${n}-1`], ["ink", `${n}-2`]]),
  ...["foreground", "queued", "done"].flatMap((n) => [[`wave-${n}`, "wave-1"], [`wave-${n}`, "wave-2"]]),
  ["rop-foreground", "rop"], ["photo-foreground", "photo"],
  ...[1, 2, 3, 4].map((i) => ["ink", `heat-${i}`]), ["heat-on-dark", "heat-5"], ["heat-on-dark", "heat-6"],
];
const SHAPE = [["input", "card"], ["input", "background"], ["input", "muted"], ["ring", "background"], ["ring", "card"], ["ring", "sidebar"], ["rop", "card"], ["muted-foreground", "card"], ["chart-1", "card"]];

test.each(MODES)("nền %s: chữ đạt 4,5:1, hình đạt 3:1", (_, of) => {
  const low = (pairs: string[][], min: number) => pairs.map(([a, b]) => [`${a}/${b}`, contrast(a, b, of)] as const).filter(([, c]) => c < min);
  expect(low(TEXT, 4.5)).toEqual([]);
  expect(low(SHAPE, 3)).toEqual([]);
});

test("nền tối chỉ đổi những tên có ở nền sáng", () => {
  expect(Object.keys(names(night)).filter((n) => !token[n])).toEqual([]);
});

// Mô phỏng mù màu của Machado và cộng sự (2009), mức nặng nhất; khoảng cách trong OKLab nhân 100.
const SEEN = {
  protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
  normal: [[1, 0, 0], [0, 1, 0], [0, 0, 1]],
};
function oklab(rgb: number[]) {
  const mul = (m: number[][], v: number[]) => m.map((r) => r.reduce((s, x, i) => s + x * v[i], 0));
  const lms = mul([[0.4122214708, 0.5363325363, 0.0514459929], [0.2119034982, 0.6806995451, 0.1073969566], [0.0883024619, 0.2817188376, 0.6299787005]], rgb).map(Math.cbrt);
  return mul([[0.2104542553, 0.793617785, -0.0040720468], [1.9779984951, -2.428592205, 0.4505937099], [0.0259040371, 0.7827717662, -0.808675766]], lms);
}
function apart(a: string, b: string, kind: keyof typeof SEEN) {
  const [p, q] = [a, b].map((n) => oklab(SEEN[kind].map((r) => Math.min(1, Math.max(0, r.reduce((s, x, i) => s + x * linear(color(n))[i], 0))))));
  return 100 * Math.hypot(...p.map((x, i) => x - q[i]));
}

test("hai đường của biểu đồ theo phút phân biệt được, kể cả khi mù màu đỏ hoặc xanh lá", () => {
  for (const kind of ["protan", "deutan"] as const) expect(apart("wave-queued", "wave-done", kind)).toBeGreaterThanOrEqual(8);
  expect(apart("wave-queued", "wave-done", "normal")).toBeGreaterThanOrEqual(15);
});

test("thang màu Grad-CAM trên trang giống thang tô lên ảnh, và sáng dần", () => {
  const painted = read("../services/inference/gradcam.py").match(/^COLORS = \((.*)\)$/m)![1].match(/#[0-9a-f]{6}/g)!;
  const steps = painted.map((_, i) => `cam-${i + 1}`);
  expect(steps.map((n) => dark[n])).toEqual(painted);
  expect(read("src/styles/index.css")).toContain(`.cam-scale { background: linear-gradient(to right, ${steps.map((n) => `var(--color-${n})`).join(", ")}); }`);
  expect(painted.map(light)).toEqual(painted.map(light).sort((a, b) => a - b));
});

const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((f) => (f.isDirectory() ? files(join(dir, f.name)) : [join(dir, f.name)]));

test("mã màu chỉ nằm trong tokens.css, và mọi tên màu được dùng đều có thật", () => {
  const used = new Set<string>();
  for (const f of files("src")) {
    if (f.endsWith("tokens.css")) continue;
    const text = read(f);
    expect(text.match(/#[0-9a-fA-F]{3,8}\b(?![\w-])|\b(?:rgba?|hsla?|oklch|oklab|light-dark)\(/g), f).toBeNull();
    for (const m of text.matchAll(/var\(--color-([\w-]+)\)/g)) used.add(m[1]);
    for (const m of text.matchAll(/(?<![\w-])(?:bg|text|fill|stroke|ring|border)-([a-z][a-z-]*(?:-\d+)?)(?:\/\d+)?(?=["'\s`])/g)) used.add(m[1]);
  }
  const NOT_COLOR = /^(xs|sm|base|lg|color|\dxl|xl|left|right|center|balance|dashed|solid|separate|transparent|spacing-.*|[btylrx](-\d+)?)$/;
  expect(used.size).toBeGreaterThan(20);
  expect([...used].filter((n) => !token[n] && !NOT_COLOR.test(n))).toEqual([]);
});

test("font nằm trong bản build, không gọi máy chủ khác", () => {
  for (const f of [...files("src"), "index.html"]) expect(read(f), f).not.toMatch(/fonts\.(googleapis|gstatic)\.com|@import\s+(url\()?["']?https?:/);
});

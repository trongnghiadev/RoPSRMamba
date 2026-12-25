import { readdirSync, readFileSync } from "node:fs";
import { expect, test } from "vitest";
import { PAGES, IMAGE_PAGE } from "@/lib/pages";

const read = (p: string) => readFileSync(p, "utf8").replace(/\r\n/g, "\n");
const doc = read("DESIGN_SYSTEM.md"), css = read("src/styles/tokens.css");
const [day, night] = css.split(".dark {").map((part) => Object.fromEntries([...part.matchAll(/--color-([\w-]+):\s*(#[0-9a-f]{6});/g)].map((m) => [m[1], m[2]])));

test("bảng màu trong tài liệu giống hệt tokens.css, không thừa không thiếu", () => {
  const rows = [...doc.matchAll(/^\| `([\w-]+)` \| `(#[0-9a-f]{6})` \| (?:`(#[0-9a-f]{6})`|như sáng) \|/gm)].map((m) => m.slice(1));
  expect(new Set(rows.map((r) => r[0])).size).toBe(rows.length);
  expect(Object.fromEntries(rows)).toEqual(day);
  expect(Object.fromEntries(rows.filter((r) => r[2]).map((r) => [r[0], r[2]]))).toEqual(night);
});

test("bo góc và bóng trong tài liệu giống tokens.css", () => {
  const rows = Object.fromEntries([...doc.matchAll(/^\| `(--(?:radius|shadow)-\w+)` \| `([^`]+)` \|/gm)].map((m) => [m[1], m[2]]));
  expect(rows).toEqual(Object.fromEntries([...css.matchAll(/(--(?:radius|shadow)-\w+):\s*([^;]+);/g)].map((m) => [m[1], m[2]])));
});

test("tỉ lệ tương phản ghi trong tài liệu là số tính được", () => {
  const light = (hex: string) => [0.2126, 0.7152, 0.0722].reduce((s, w, i) => { const c = parseInt(hex.slice(1 + 2 * i, 3 + 2 * i), 16) / 255; return s + w * (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4); }, 0);
  const rows = [...doc.matchAll(/^\| `([\w-]+)` \| `([\w-]+)` \| (\d+,\d) \| (\d+,\d) \|$/gm)];
  expect(rows.length).toBeGreaterThan(15);
  for (const [, a, b, ...both] of rows) for (const [i, said] of both.entries()) {
    const of = i ? { ...day, ...night } : day, [x, y] = [light(of[a]), light(of[b])].sort((p, q) => q - p);
    expect(`${a}/${b} ${(Math.floor(((x + 0.05) / (y + 0.05)) * 10) / 10).toFixed(1).replace(".", ",")}`).toBe(`${a}/${b} ${said}`);
  }
});

test("mục Component kể đủ mọi component dùng chung và không kể tên không có thật", () => {
  const part = doc.slice(doc.indexOf("## 7. Component"), doc.indexOf("## 8. "));
  const named = new Set([...part.matchAll(/^\| `([A-Z]\w+)`/gm)].map((m) => m[1]));
  const exported = (p: string) => [...read(p).matchAll(/^export (?:function|const) ([A-Z][a-z]\w*)/gm)].map((m) => m[1]);
  const shared = ["components/Card", "components/Common", "components/Confirm", "components/Gate", "components/DataTable", "components/Pager", "components/Link", "components/layout/Shell", "components/layout/AppSidebar", "components/layout/Header", "features/live/LiveCards"].flatMap((f) => exported(`src/${f}.tsx`));
  const ui = readdirSync("src/components/ui").map((f) => f.replace(".tsx", "").replace(/(^|-)(\w)/g, (_, __, c) => c.toUpperCase()));
  expect([...named].sort()).toEqual([...new Set([...shared, ...ui])].sort());
  const button = read("src/components/ui/button.tsx");
  const variants = button.slice(button.indexOf("variant: {"), button.indexOf("size: {"));
  expect([...part.matchAll(/^\| `Button` `(\w+)`/gm)].map((m) => m[1]).sort()).toEqual([...variants.matchAll(/^ {8}(\w+):/gm)].map((m) => m[1]).sort());
});

test("thẻ chỉ có năm màu; nền biển và thẻ trong chỉ ở trang trực tiếp", () => {
  const styles = read("src/styles/index.css"), card = read("src/components/Card.tsx");
  const tones = [...card.match(/export const TONES = \{(.*)\} as const/)![1].matchAll(/(\w+): "([^"]+)"/g)].map((m) => [m[1], m[2].split(" ").at(-1)!]);
  expect(tones.map((t) => t[1]).sort()).toEqual([...styles.matchAll(/^ {2}\.(tile-(?!wave)\w+|pearl) \{/gm)].map((m) => m[1]).sort());
  for (const [tone, look] of tones) expect(doc).toMatch(new RegExp(`^\\| \`${tone}\` \\|.*\`\\.${look}\``, "m"));
  for (const f of (readdirSync("src", { recursive: true }) as string[]).map((p) => p.replaceAll("\\", "/")).filter((p) => p.endsWith(".tsx") && p !== "components/Card.tsx")) {
    const text = read(`src/${f}`);
    expect(text, f).not.toMatch(/["'\s`](?:tile|tile-(?!wave)\w+|pearl)["'\s`]/);          // màu thẻ chỉ lấy qua TONES
    if (!f.startsWith("features/live/")) expect(text, f).not.toMatch(/kind="glass"|["'\s](?:sea|part-\w+|tile-wave)["'\s]/);
  }
});

test("lớp CSS và trang nêu trong tài liệu đều có thật", () => {
  const styles = read("src/styles/index.css");
  const real = new Set([...styles.matchAll(/\.([a-z][\w-]*)/g)].map((m) => m[1]));
  const named = [...doc.matchAll(/`(\.[^`]+)`/g)].flatMap((m) => [...m[1].matchAll(/\.([a-z][\w-]*)/g)].map((c) => c[1]));
  expect(named.length).toBeGreaterThan(10);
  expect(named.filter((c) => !real.has(c))).toEqual([]);
  for (const p of [...PAGES, IMAGE_PAGE]) expect(doc).toContain(`\`${p.href}\``);
});

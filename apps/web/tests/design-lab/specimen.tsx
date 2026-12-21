import { readFileSync } from "node:fs";
import { join, resolve } from "node:path";
import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ArrowDown, CheckCircle2, FileText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

export const evidence = resolve("../../docs/audits/unified-v1");

// Load the actual root cascade (including layered utilities) without exposing a Next route.
function builtStyles() {
  const login = readFileSync(".next/server/app/admin/login.html", "utf8");
  const sheets = [...login.matchAll(/rel="stylesheet" href="\/_next\/(static\/chunks\/[\w.-]+\.css)"/g)];
  const css = sheets.map(([, path]) => readFileSync(join(".next", path), "utf8")).join("\n");
  if (!css.includes("--v4-canvas") || !css.includes(".min-h-11")) throw Error("Run npm run build and check root styles");
  return css;
}

function faces() {
  return ["noto-sans-thai", "noto-sans-thai-looped"].flatMap(family =>
    ["thai", "latin"].map(script => {
      const file = join(evidence, "fonts", `${family}-${script}-wght-normal.woff2`);
      return `@font-face { font-family: ${family}; font-weight: 100 900; font-display: swap;
        src: url(data:font/woff2;base64,${readFileSync(file, "base64")}) format("woff2");
        unicode-range: ${script === "thai" ? "U+0E01-0E5B" : "U+0000-00FF,U+2000-206F"}; }`;
    })
  ).join("\n");
}

const candidates = [
  { id: "A", scale: "standard", family: "Sans" },
  { id: "B", scale: "standard", family: "Looped" },
  { id: "C", scale: "large", family: "Sans" },
  { id: "D", scale: "large", family: "Looped" },
] as const;

function Sample({ id, scale, family }: typeof candidates[number]) {
  return (
    <article data-scale={scale} data-family={family} aria-labelledby={`${id}-key ${id}`}>
      <div id={`${id}-key`} className="sample-key" lang="en"><b>{id}</b>Noto Sans Thai{family === "Looped" && " Looped"} · {scale}</div>
      <h2 id={id}>ตรวจสอบไฟล์ PDF</h2>
      <p>ตรวจชื่อและลำดับหน้าก่อนบันทึก เพื่อให้ได้เอกสารที่ถูกต้อง</p>
      <div className="sample-file">
        <FileText aria-hidden="true" />
        <div>
          <strong>บันทึกการประชุมครั้งที่_๑๒_ฝ่ายจัดซื้อและบำรุงรักษา_RCAT-Report-2026-Final.pdf</strong>
          <small>12 หน้า · 2.48 MB · 09:45 น.</small>
        </div>
      </div>
      <label htmlFor={`name-${id}`}>ชื่อไฟล์ผลลัพธ์</label>
      <Input id={`name-${id}`} name={`filename-${id}`} autoComplete="off" defaultValue="ปีนี้.pdf" />
      <details>
        <summary>รายละเอียดไฟล์</summary>
        <table><caption>ข้อมูลเอกสาร</caption>
          <tbody><tr><th scope="row">จำนวนหน้า</th><td>12</td></tr>
          <tr><th scope="row">ขนาดไฟล์</th><td>2.48 MB</td></tr></tbody>
        </table>
      </details>
      <div className="sample-actions">
        <Button asChild><a href="#review">ดูผลเปรียบเทียบ<ArrowDown aria-hidden="true" /></a></Button>
        <Button type="button" variant="outline" disabled>ดาวน์โหลด</Button>
      </div>
    </article>
  );
}

export function specimen() {
  const markup = renderToStaticMarkup(
    <main>
      <header>
        <strong lang="en">RCAT PDF Hub · Design Lab</strong>
        <h1>เปรียบเทียบตัวอักษรไทยและอังกฤษ</h1>
      </header>
      <div className="samples">{candidates.map(item => <Sample key={item.id} {...item} />)}</div>
      <footer id="review" tabIndex={-1}>
        <CheckCircle2 aria-hidden="true" />
        <p>เทียบรูปทรงตัวอักษร A กับ B และ C กับ D แล้วเทียบขนาด A กับ C และ B กับ D</p>
      </footer>
      <template id="font-license">{readFileSync(join(evidence, "fonts", "OFL.txt"), "utf8")}</template>
    </main>
  );
  return `<!doctype html><html lang="th"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>RCAT PDF Hub · Design Lab</title><style>${builtStyles()}\n${faces()}\n${readFileSync(join(__dirname, "candidate.css"), "utf8")}</style>
    </head><body class="lab">${markup}</body></html>`;
}

// No lab overrides here. Measure the component defaults against the built cascade.
export function controlSample() {
  return renderToStaticMarkup(<html lang="th"><head><style>{builtStyles()}</style></head>
    <body><Button size="sm">เลือกไฟล์ PDF</Button><Input name="search" autoComplete="off" aria-label="ค้นหา" /></body></html>);
}

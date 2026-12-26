import * as React from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ArrowUp } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";

// Server-render real primitives without adding a reachable preview route.
export function foundationSample() {
  return renderToStaticMarkup(
    <main data-rcat-ui="v1">
      <div className="rcatContainer">
        <h1>ตรวจสอบไฟล์</h1>
        <label className="rcatLabel" htmlFor="filename">ชื่อไฟล์ PDF</label>
        <Input id="filename" name="filename" autoComplete="off" defaultValue="บันทึกการประชุม.pdf" />
        <Button size="sm">ย้อนกลับ</Button>
        <Button disabled>ดาวน์โหลด</Button>
        <Button asChild variant="outline"><a href="#finish">ดูผลลัพธ์</a></Button>
        <Button size="lg" variant="destructive">ลบ</Button>
        <Button size="icon" variant="ghost" aria-label="เลื่อนขึ้น"><ArrowUp aria-hidden="true" /></Button>
        <p id="finish" tabIndex={-1}>ผลลัพธ์</p>
      </div>
    </main>,
  );
}

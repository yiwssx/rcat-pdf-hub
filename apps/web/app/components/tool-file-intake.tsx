"use client";

import { type FocusEvent, useLayoutEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, X } from "lucide-react";
import "./merge-intake.css";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import type { UploadedFile } from "../../lib/api";
import type { ToolDefinition } from "./v3-ui";
import { isEligibleToolFile, TOOL_INPUT_RULES, validateToolInputs } from "./tool-input-rules";
import { TaskJourneyNav } from "./task-journey";

type Props = {
  tool: ToolDefinition;
  files: UploadedFile[];
  selectedIds: string[];
  busy: boolean;
  uploadError?: string | null;
  onChange: (ids: string[]) => void;
  onUpload: (files: FileList | null) => void;
  onContinue: (ids: string[]) => void;
};

// The ready CTA and sticky application header can cover keyboard focus.
function revealMergeControl(event: FocusEvent<HTMLElement>) {
  const target = event.target;
  if (target.matches(".v3RecentFile :focus-visible") ||
      (target.matches(".v3IntakeNextAction:focus-visible") && getComputedStyle(target).position !== "fixed")) {
    target.scrollIntoView({ block: "nearest" });
  }
}

export function ToolFileIntake({ tool, files, selectedIds, busy, uploadError, onChange, onUpload, onContinue }: Props) {
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");
  const [mergeReviewStatus, setMergeReviewStatus] = useState("");
  const isMerge = tool.id === "merge-pdf";
  const review = useRef<HTMLDivElement>(null);
  const searchInput = useRef<HTMLInputElement>(null);
  const pendingFocus = useRef<{ row: number; action: "up" | "down" | "remove" } | null>(null);

  // Moving a keyed row can detach the focused node or disable the boundary arrow.
  useLayoutEffect(() => {
    const target = pendingFocus.current;
    if (!target) return;
    pendingFocus.current = null;
    const row = review.current?.children[target.row];
    const button = row?.querySelector<HTMLButtonElement>(`[data-action="${target.action}"]`);
    (button ?? searchInput.current)?.focus();
  }, [selectedIds]);

  const rule = TOOL_INPUT_RULES[tool.id];
  const eligible = useMemo(() => files.filter((file) => isEligibleToolFile(tool.id, file)), [files, tool.id]);
  const displayed = eligible.filter((file) => file.original_name.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase())).slice(0, 100);
  const selected = selectedIds.map((id) => files.find((file) => file.id === id)).filter((file): file is UploadedFile => Boolean(file));
  const multi = !rule.max || rule.max > 1;
  const validation = selected.length !== selectedIds.length ? "ไฟล์บางรายการไม่อยู่ในคลังไฟล์ที่คุณเข้าถึงได้" : validateToolInputs(tool.id, selected);

  function toggle(id: string) {
    setError("");
    if (!multi) {
      onChange([id]);
    } else {
      onChange(selectedIds.includes(id) ? selectedIds.filter((value) => value !== id) : [...selectedIds, id]);
    }
  }

  function reorder(id: string, step: number) {
    const from = selectedIds.indexOf(id);
    const to = from + step;
    if (from < 0 || to < 0 || to >= selectedIds.length) return;
    const copy = [...selectedIds];
    [copy[from], copy[to]] = [copy[to], copy[from]];
    if (isMerge) {
      const up = to === copy.length - 1 || (step < 0 && to > 0);
      pendingFocus.current = { row: to, action: up ? "up" : "down" };
      const name = selected.find(file => file.id === id)?.original_name;
      if (name) setMergeReviewStatus(`ย้าย ${name} ไปตำแหน่ง ${to + 1} จาก ${copy.length}`);
    }
    onChange(copy);
  }

  function continueTask() {
    if (validation) {
      setError(validation);
      return;
    }
    onContinue(selectedIds);
  }

  return (
    <main
      className={isMerge ? "v3Main mergeIntake" : "v3Main"}
      id="workspace"
      data-rcat-ui={isMerge ? "v1" : undefined}
      onFocus={isMerge ? revealMergeControl : undefined}
    >
      <section className="v3HomeTitle">
        <div>
          <span className="v3Kicker">ขั้นตอนที่ 1 · เลือกไฟล์</span>
          <h1>{tool.title}</h1>
          <p>{tool.description} — เลือกเฉพาะไฟล์ที่จะใช้ ระบบจะไม่เพิ่มไฟล์อื่นให้อัตโนมัติ</p>
          <p>ต้องเลือกอย่างน้อย {rule.min} ไฟล์{rule.max ? ` และไม่เกิน ${rule.max} ไฟล์` : ""}{rule.pdfPreview ? " · มีตัวอย่าง PDF หลังเลือก" : ""}</p>
        </div>
        <a className="v3TextLink" href="/">← เครื่องมือทั้งหมด</a>
      </section>
      <TaskJourneyNav stage="intake" kind={rule.flow} />
      {uploadError && <p role="alert" className="v3UploadError">อัปโหลดไฟล์ไม่สำเร็จ: {uploadError} โปรดลองอีกครั้งหลังตรวจสอบระบบ</p>}
      <section className="v3StartGrid" aria-label="เลือกไฟล์สำหรับเครื่องมือ">
        <div className="v3Dropzone">
          <input id="files" type="file" accept={rule.accept} multiple={multi} disabled={busy} onChange={(event) => { onUpload(event.currentTarget.files); event.currentTarget.value = ""; }}/>
          <label htmlFor="files">
            <span className="v3DropIcon">＋</span>
            <strong>อัปโหลดไฟล์สำหรับ {tool.title}</strong>
            <p>หลังอัปโหลด โปรดตรวจสอบรายการไฟล์ที่เลือก แล้วใช้ปุ่มดำเนินการด้านล่าง</p>
            <span className="v3UploadButton">เลือกไฟล์จากเครื่อง</span>
          </label>
        </div>
        <div className="v3RecentCard">
          <div className="v3SectionHead">
            <div><span className="v3Kicker">MY FILES</span><h2>เลือกจากคลังไฟล์</h2></div>
            <a href="/files">เปิดคลังไฟล์</a>
          </div>
          <label className="v3Field">
            ค้นหาชื่อไฟล์
            <Input ref={searchInput} type="search" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="ค้นหาไฟล์ที่รองรับ" />
          </label>
          <div className="v3RecentList" aria-label="ไฟล์ที่รองรับ">
            {displayed.length === 0 && <p className="v3EmptyMini">ไม่พบไฟล์ที่รองรับเครื่องมือนี้</p>}
            {displayed.map((file) => (
              <label key={file.id} className="v3RecentFile">
                <input type={multi ? "checkbox" : "radio"} name={multi ? undefined : "tool-input"} checked={selectedIds.includes(file.id)} onChange={() => toggle(file.id)} aria-label={file.original_name} />
                <span><strong>{file.original_name}</strong><small>{file.content_type}</small></span>
              </label>
            ))}
          </div>
          {eligible.length > 100 && <small>แสดงสูงสุด 100 รายการจาก {eligible.length} รายการ · ใช้ช่องค้นหาเพื่อเลือกไฟล์อื่น</small>}
        </div>
      </section>
      <section className={`v3RecentCard v3IntakeReview${!validation && !busy ? " isReady" : ""}`} aria-label="ตรวจรายการไฟล์ก่อนดำเนินการ">
        <div className="v3SectionHead v3IntakeReviewHead">
          <div><span className="v3Kicker">REVIEW INPUTS</span><h2>ไฟล์ที่เลือก {selected.length} รายการ</h2></div>
          <Button type="button" className="v3PrimaryAction v3IntakeNextAction" disabled={busy || Boolean(validation)} onClick={continueTask}>ตั้งค่าและดำเนินการ →</Button>
        </div>
        {selected.length === 0 && <p>ยังไม่ได้เลือกไฟล์</p>}
        <div className="v3RecentList" ref={review}>
          {selected.map((file, i) => (
            <div className="v3RecentFile" key={file.id}>
              <span>{i + 1}</span><span><strong>{file.original_name}</strong></span>
              {isMerge ? (
                <span className="mergeActions" role="group" aria-label={file.original_name}>
                  <Button type="button" size="icon" variant="outline" data-action="up"
                    aria-label={`เลื่อน ${file.original_name} ขึ้น`} disabled={i === 0} onClick={() => reorder(file.id, -1)}>
                    <ArrowUp aria-hidden="true" />
                  </Button>
                  <Button type="button" size="icon" variant="outline" data-action="down"
                    aria-label={`เลื่อน ${file.original_name} ลง`} disabled={i === selected.length - 1} onClick={() => reorder(file.id, 1)}>
                    <ArrowDown aria-hidden="true" />
                  </Button>
                  <Button type="button" size="icon" variant="outline" data-action="remove"
                    aria-label={`นำ ${file.original_name} ออก`} onClick={() => {
                      pendingFocus.current = { row: Math.min(i, selected.length - 2), action: "remove" };
                      setMergeReviewStatus(`นำ ${file.original_name} ออก เหลือ ${selected.length - 1} รายการ`);
                      onChange(selectedIds.filter((id) => id !== file.id));
                    }}>
                    <X aria-hidden="true" />
                  </Button>
                </span>
              ) : (
                <>
                  {multi && <span>
                    <button type="button" aria-label={`เลื่อน ${file.original_name} ขึ้น`} disabled={i === 0} onClick={() => reorder(file.id, -1)}>↑</button>
                    <button type="button" aria-label={`เลื่อน ${file.original_name} ลง`} disabled={i === selected.length - 1} onClick={() => reorder(file.id, 1)}>↓</button>
                  </span>}
                  <button type="button" aria-label={`นำ ${file.original_name} ออก`} onClick={() => onChange(selectedIds.filter((id) => id !== file.id))}>×</button>
                </>
              )}
            </div>
          ))}
        </div>
        {isMerge && <p role="status" aria-label="สถานะการจัดลำดับไฟล์" className="mergeReviewStatus">{mergeReviewStatus}</p>}
        {(validation || error) && <p role="status">{error || validation}</p>}
      </section>
    </main>
  );
}

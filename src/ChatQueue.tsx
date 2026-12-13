import { useState } from "react";
import { ArrowUpToLine, Check, ChevronDown, Globe, ListOrdered, Pencil, Play, X } from "lucide-react";
import type { QueuedTurn } from "./queueStorage";

type Props = {
  items: QueuedTurn[];
  editing: string | null;
  onEdit: (id: string | null) => void;
  onChange: (items: QueuedTurn[]) => void;
  onResume?: () => void;
};

export function ChatQueue({ items, editing, onEdit, onChange, onResume }: Props) {
  const [expanded, setExpanded] = useState(false);
  const [draft, setDraft] = useState("");
  const open = expanded || !!editing;

  function save() {
    if (!draft.trim()) return;
    onChange(items.map(item => item.id === editing ? { ...item, text: draft.trim() } : item));
    onEdit(null);
  }

  return <section className={open ? "chat-queue expanded" : "chat-queue"} aria-label="채팅 대기열">
    <div className="queue-head">
      <ListOrdered size={16} />
      {open && <span>대기 중 {items.length}개</span>}
      {onResume && !editing && <button type="button" title="대기열 실행" aria-label="대기열 실행" onClick={onResume}><Play size={14} />계속</button>}
      {open && !editing && <button type="button" aria-label="대기열 접기" onClick={() => setExpanded(false)}><ChevronDown size={16} /></button>}
    </div>
    <div className="queue-list">
      {(open ? items : items.slice(0, 1)).map((item, index) => (
        <div className="queue-row" key={item.id}>
          {item.webSearch && <Globe size={13} aria-label="웹 검색 자동" />}
          {editing === item.id ? <>
            <textarea autoFocus aria-label="대기 메시지 수정" rows={2} value={draft} onChange={event => setDraft(event.target.value)}
              onKeyDown={event => {
                if (event.nativeEvent.isComposing) return;
                if (event.key === "Escape") onEdit(null);
                if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); save(); }
              }} />
            <button type="button" aria-label="수정 저장" disabled={!draft.trim()} onClick={save}><Check size={15} /></button>
            <button type="button" aria-label="수정 취소" onClick={() => onEdit(null)}><X size={15} /></button>
          </> : <>
            <span className="queue-text" title={item.text}>{item.text}</span>
            {!open && items.length > 1 && <button type="button" aria-label="대기열 펼치기" onClick={() => setExpanded(true)}>+{items.length - 1}</button>}
            {index > 0 && <button type="button" title="맨 앞으로 이동" aria-label="맨 앞으로 이동"
              onClick={() => onChange([item, ...items.filter(other => other.id !== item.id)])}><ArrowUpToLine size={14} /></button>}
            <button type="button" title="수정" aria-label="대기 메시지 수정" disabled={!!editing}
              onClick={() => { setDraft(item.text); onEdit(item.id); }}><Pencil size={14} /></button>
            <button type="button" title="삭제" aria-label="대기 메시지 삭제"
              onClick={() => onChange(items.filter(other => other.id !== item.id))}><X size={15} /></button>
          </>}
        </div>
      ))}
    </div>
  </section>;
}

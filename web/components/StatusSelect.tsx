"use client";
import { STATUS_LABEL, statusLabel } from "@/lib/labels";

// Every application status, in pipeline order - or only those in `only` (the
// online copy: the three it can set). A current status not in the list still
// shows, and cannot be picked again.
export function StatusSelect({ value, onChange, disabled, name, only }: {
  value?: string; onChange?: (status: string) => void; disabled?: boolean; name?: string;
  only?: string[];
}) {
  const current = value || "not_applied";
  const offered = Object.entries(STATUS_LABEL).filter(([v]) => !only || only.includes(v));
  return (
    <select className="stsel" name={name} value={onChange ? current : undefined}
            defaultValue={onChange ? undefined : value} disabled={disabled}
            onChange={onChange ? (e) => onChange(e.target.value) : undefined}>
      {!offered.some(([v]) => v === current) && <option value={current} disabled>{statusLabel(current)}</option>}
      {offered.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
    </select>
  );
}

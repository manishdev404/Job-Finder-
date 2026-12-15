"use client";
import { STATUS_LABEL, statusLabel } from "@/lib/labels";

// Every application status, in pipeline order. A job still carrying a status
// that is no longer offered (from the old AI apply engine) shows it as well.
export function StatusSelect({ value, onChange, disabled, name }: {
  value?: string; onChange?: (status: string) => void; disabled?: boolean; name?: string;
}) {
  const current = value || "not_applied";
  return (
    <select className="stsel" name={name} value={onChange ? current : undefined}
            defaultValue={onChange ? undefined : value} disabled={disabled}
            onChange={onChange ? (e) => onChange(e.target.value) : undefined}>
      {!(current in STATUS_LABEL) && <option value={current} disabled>{statusLabel(current)}</option>}
      {Object.entries(STATUS_LABEL).map(([v, label]) => <option key={v} value={v}>{label}</option>)}
    </select>
  );
}

"use client";

import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/overlays";
import { Input, Label, Select } from "@/components/ui/primitives";
import { RANGES, useUI } from "@/stores/ui";

export function TimeRangePicker() {
  const { rangeMinutes, customRange, setRange, setCustomRange } = useUI();
  const [open, setOpen] = useState(false);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  return (
    <>
      <Select
        aria-label="Time range"
        value={customRange ? "custom" : String(rangeMinutes)}
        onChange={(e) => (e.target.value === "custom" ? setOpen(true) : setRange(Number(e.target.value)))}
      >
        {RANGES.map((r) => (
          <option key={r.key} value={r.minutes}>
            {r.label}
          </option>
        ))}
        <option value="custom">{customRange ? "Custom range" : "Custom…"}</option>
      </Select>
      <Dialog open={open} onOpenChange={setOpen} title="Custom time range">
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1">
            <Label>Start</Label>
            <Input type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label>End</Label>
            <Input type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} />
          </div>
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <Button variant="ghost" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button
            disabled={!start || !end || new Date(start) >= new Date(end)}
            onClick={() => {
              setCustomRange({ start: new Date(start).toISOString(), end: new Date(end).toISOString() });
              setOpen(false);
            }}
          >
            Apply
          </Button>
        </div>
      </Dialog>
    </>
  );
}

/** Query-string fragment for the current range. */
export function useRangeParams(): Record<string, string | number> {
  const { rangeMinutes, customRange } = useUI();
  const start = customRange?.start;
  const end = customRange?.end;
  // Stable identity: consumers use this object in effect/query dependencies.
  return useMemo(() => {
    const r: Record<string, string | number> = start && end ? { start, end } : { minutes: rangeMinutes };
    return r;
  }, [start, end, rangeMinutes]);
}

"use client";
// The PIN screen of the online copy (see proxy.ts). Four boxes, one digit
// each; the PIN is checked as soon as the fourth digit is typed.
import { useEffect, useRef, useState } from "react";

const LENGTH = 4;

export default function UnlockPage() {
  const [digits, setDigits] = useState<string[]>(Array(LENGTH).fill(""));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const boxes = useRef<(HTMLInputElement | null)[]>([]);

  useEffect(() => { boxes.current[0]?.focus(); }, []);

  async function check(pin: string) {
    setBusy(true);
    setError("");
    try {
      const r = await fetch("/api/unlock", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin }),
      });
      if (r.ok) {
        const next = new URLSearchParams(window.location.search).get("next") || "/";
        // only a path on this site, never another site
        window.location.replace(next.startsWith("/") && !next.startsWith("//") ? next : "/");
        return;
      }
      setError("Wrong PIN, try again");
    } catch {
      setError("Could not check the PIN, check your connection");
    }
    setDigits(Array(LENGTH).fill(""));
    setBusy(false);
    setTimeout(() => boxes.current[0]?.focus(), 0);
  }

  function type(i: number, value: string) {
    const typed = value.replace(/\D/g, "");
    if (!typed) {
      setDigits((d) => d.map((x, k) => (k === i ? "" : x)));
      return;
    }
    // one digit, or a whole pasted PIN
    const next = [...digits];
    for (let k = 0; k < typed.length && i + k < LENGTH; k++) next[i + k] = typed[k];
    setDigits(next);
    const filled = next.findIndex((x) => !x);
    if (filled === -1) check(next.join(""));
    else boxes.current[Math.min(i + typed.length, LENGTH - 1)]?.focus();
  }

  function key(i: number, e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Backspace" && !digits[i] && i > 0) boxes.current[i - 1]?.focus();
  }

  return (
    <main className="unlock">
      <div className="unlock-card">
        <div className="brand unlock-brand"><span className="mark">◎</span><span className="brandname">Job Radar</span></div>
        <h1>Enter PIN</h1>
        <div className="unlock-boxes">
          {digits.map((d, i) => (
            <input
              key={i}
              ref={(el) => { boxes.current[i] = el; }}
              type="password"
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={LENGTH}
              value={d}
              disabled={busy}
              aria-label={`PIN digit ${i + 1}`}
              onChange={(e) => type(i, e.target.value)}
              onKeyDown={(e) => key(i, e)}
            />
          ))}
        </div>
        <div className="unlock-msg" role="status">{busy ? "Checking..." : error}</div>
      </div>
    </main>
  );
}

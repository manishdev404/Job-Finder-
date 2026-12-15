"use client";
import { useState } from "react";
import { initials, logoUrl } from "@/lib/format";

// A company's favicon. Google answers a domain it has no icon for with a
// generic globe or a 404, so a failed load shows the company's initials.
export function Logo({ domain, company, size }: {
  domain?: string | null; company?: string | null; size?: number;
}) {
  const src = logoUrl(domain);
  const [failed, setFailed] = useState<string | null>(null);
  if (!src || failed === src) return <span className="init">{initials(company)}</span>;
  // eslint-disable-next-line @next/next/no-img-element -- tiny third-party icons; next/image adds nothing here
  return <img src={src} alt="" width={size} height={size} loading="lazy" onError={() => setFailed(src)} />;
}

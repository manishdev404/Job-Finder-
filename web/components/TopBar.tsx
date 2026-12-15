import type { ReactNode } from "react";

// The bar across the top of every page: the brand, then the page's numbers.
export function TopBar({ children }: { children?: ReactNode }) {
  return (
    <header className="topbar">
      <div className="brand">
        <span className="mark">◎</span>
        <span className="brandname">Job Radar</span>
      </div>
      <div className="stats">{children}</div>
    </header>
  );
}

export function Stat({ label, title, className, children }: {
  label: string; title?: string; className?: string; children: ReactNode;
}) {
  return (
    <div className="stat" title={title}>
      <div className="label">{label}</div>
      <div className={className ? `value ${className}` : "value"}>{children}</div>
    </div>
  );
}

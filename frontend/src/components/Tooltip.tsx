"use client";

import { useId, useState } from "react";

type Props = {
  content: string;
  children: React.ReactNode;
  fixedWidth?: boolean;
};

export function Tooltip({ content, children, fixedWidth }: Props) {
  const id = useId();
  const [visible, setVisible] = useState(false);

  return (
    <div
      className="relative inline-flex"
      onMouseEnter={() => setVisible(true)}
      onMouseLeave={() => setVisible(false)}
      onFocus={() => setVisible(true)}
      onBlur={() => setVisible(false)}
    >
      <div aria-describedby={visible ? id : undefined} className="inline-flex">
        {children}
      </div>
      {visible && (
        <div
          id={id}
          role="tooltip"
          className={`pointer-events-none absolute bottom-full left-1/2 z-50 mb-2 -translate-x-1/2 whitespace-normal rounded-lg border border-zinc-200 bg-white px-3 py-2 text-[11px] leading-4 font-medium text-zinc-700 shadow-lg ${fixedWidth ? "w-[240px] max-w-[240px] text-center" : "max-w-[320px]"
            }`}
        >
          {content}
          <span
            aria-hidden
            className="absolute left-1/2 top-full -mt-[5px] h-2 w-2 -translate-x-1/2 rotate-45 border-b border-r border-zinc-200 bg-white"
          />
        </div>
      )}
    </div>
  );
}

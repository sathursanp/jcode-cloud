import type { ButtonHTMLAttributes } from "react";

export function PillButton({ className = "", type = "button", ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button className={`pill-button${className ? ` ${className}` : ""}`} type={type} {...props} />;
}

import type { ButtonHTMLAttributes } from "react";

export function QuietButton({ className = "", type = "button", ...props }: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button className={`quiet-button${className ? ` ${className}` : ""}`} type={type} {...props} />;
}

import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { cn } from "@/lib/cn";

type Variant = "primary" | "secondary" | "ghost" | "on-ink";
type Size = "sm" | "md" | "lg";

const base =
  "relative inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-full font-medium " +
  "transition-[transform,background-color,box-shadow,color,opacity] duration-[160ms] ease-[var(--ease)] " +
  "active:scale-[0.97] disabled:pointer-events-none disabled:opacity-45";

const variants: Record<Variant, string> = {
  primary: "bg-ink text-on-ink shadow-[0_8px_24px_-12px_rgba(0,0,0,0.45)] hover:opacity-90",
  secondary: "glass text-fg hover:bg-surface",
  ghost: "text-fg hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)]",
  "on-ink": "bg-on-ink text-ink hover:opacity-90",
};

const sizes: Record<Size, string> = {
  sm: "h-9 px-4 text-ui",
  md: "h-11 px-5 text-ui",
  lg: "h-13 px-6 text-body",
};

export type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: Variant;
  size?: Size;
  iconLeft?: ReactNode;
  iconRight?: ReactNode;
};

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "primary", size = "md", iconLeft, iconRight, className, children, type = "button", ...rest },
  ref,
) {
  return (
    <button ref={ref} type={type} className={cn(base, variants[variant], sizes[size], className)} {...rest}>
      {iconLeft}
      {children}
      {iconRight}
    </button>
  );
});

type IconButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  /** Read by screen readers; icon-only buttons always need one. */
  label: string;
  variant?: "glass" | "ink" | "ghost";
};

/** 40px circle with a 44px hit area. */
export const IconButton = forwardRef<HTMLButtonElement, IconButtonProps>(function IconButton(
  { label, variant = "glass", className, children, type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      aria-label={label}
      title={label}
      className={cn(
        base,
        "size-10 shrink-0 p-0 after:absolute after:-inset-0.5 after:content-['']",
        variant === "glass" && "glass text-fg hover:bg-surface",
        variant === "ink" && "bg-ink text-on-ink hover:opacity-90",
        variant === "ghost" && "text-fg-2 hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] hover:text-fg",
        className,
      )}
      {...rest}
    >
      {children}
    </button>
  );
});

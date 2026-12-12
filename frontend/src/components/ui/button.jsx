import { cva } from "class-variance-authority";

export const buttonVariants = cva("ui-button", {
  variants: { variant: { primary: "ui-button-primary", secondary: "ui-button-secondary", ghost: "ui-button-ghost" },
    size: { default: "", icon: "ui-button-icon" } },
  defaultVariants: { variant: "primary", size: "default" },
});

export function Button({ className, variant, size, type = "button", ...props }) {
  return <button type={type} className={buttonVariants({ variant, size, className })} {...props} />;
}
